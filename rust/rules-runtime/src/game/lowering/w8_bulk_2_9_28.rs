//! W8_HOOKLIST:
//! Additive Wave 8Y-9 zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` `findings`-bearing cards whose `oracle_id` begins with hex
//! `a` or `b` (excluding `p2_*` and `card_level_only`), sorted ascending, slice
//! `[135:180]`, mined from `np_project_v6_wave7_final/results.jsonl` and joined
//! against `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8y_09_bulk_2_9_28.json`).
//!
//! Covered cards & opcode specs (45 unique cards, tier `2_9`):
//!  1. `tap_targets` (`C01TapTargetsSpec`) - Fear of Sleep Paralysis (a3a1f149-febe-4ff6-9e34-8b82ef21c2ee)
//!  2. `tap_for_mana_production_multiplier_v1` (`C02TapForManaProductionMultiplierV1Spec`) - Mana Reflection (a3a8a044-283d-443e-bc40-c2f826d70c22)
//!  3. `offer_optional_effect` (`C03OfferOptionalEffectSpec`) - Verdant Eidolon (a3acc388-4015-42e4-88ff-b35a91134d12)
//!  4. `self_zone_move` (`C04SelfZoneMoveSpec`) - Bestial Bloodline (a3ae6694-6314-42e2-bc12-d0e32d49b347)
//!  5. `fixed_library_selection` (`C05FixedLibrarySelectionSpec`) - Twilight Prophet (a3afd8b9-d499-40f7-be41-f8fee6636a1d)
//!  6. `reanimate` (`C06ReanimateSpec`) - Screams from Within (a3b3b9ae-1e48-481d-80a5-7e2a26cf2f50)
//!  7. `apply_source_characteristics_until_end_of_turn` (`C07ApplySourceCharacteristicsUntilEndOfTurnSpec`) - Orcish Veteran (a3b66180-ee08-4bef-90aa-7859dc77cb10)
//!  8. `apply_if_public_condition` (`C08ApplyIfPublicConditionSpec`) - Olivia's Midnight Ambush (a3b8a08b-5409-4d5f-9bab-8a7a6376a5b9)
//!  9. `place_counters` (`C09PlaceCountersSpec`) - Struggle for Skemfar (a3bdb026-e09d-443f-ba02-fe0d5412fc97)
//!  10. `damage` (`C10DamageSpec`) - Aether Flash (a3c35742-e306-49b6-b042-db4f685c6f86)
//!  11. `extort` (`C11ExtortSpec`) - Crypt Ghast (a3c8d817-7949-4dae-b9f5-f9d952479270)
//!  12. `activated_mana_restricted_fixed_output_v1` (`C12ActivatedManaRestrictedFixedOutputV1Spec`) - Ixalli's Lorekeeper (a3ce0fa9-8742-4e2c-a8a0-00fc009f998a)
//!  13. `cast_targeted_graveyard_spell` (`C13CastTargetedGraveyardSpellSpec`) - The Dawning Archaic (a3e10b9b-9349-4b44-a46c-c825293dbd05)
//!  14. `return_graveyard_card_to_owner_hand` (`C14ReturnGraveyardCardToOwnerHandSpec`) - Eerie Soultender (a3e4d14b-818a-4a4b-8462-1de9ad844941)
//!  15. `activated_mana_fixed_output_v1` (`C15ActivatedManaFixedOutputV1Spec`) - Tournament Grounds (a3ed5d7f-c554-4d46-86e5-7bb8df2693f6)
//!  16. `choose_owner_library_position` (`C16ChooseOwnerLibraryPositionSpec`) - Return to the Sewers (a3ee8565-f34c-4073-bc94-3fe9ec6bbe8a)
//!  17. `draw` (`C17DrawSpec`) - Borrowing 100,000 Arrows (a3f10772-d055-419d-a535-4f094eaf437c)
//!  18. `discard_whole_hands` (`C18DiscardWholeHandsSpec`) - Runehorn Hellkite (a3f2c946-409f-4093-b4db-c954d3480a72)
//!  19. `return_linked_exile_to_owner_hand` (`C19ReturnLinkedExileToOwnerHandSpec`) - Ethereal Forager (a3f3a5b5-b931-4961-828c-501a33e5a0a0)
//!  20. `place_counters` (`C20PlaceCountersSpec`) - Hooded Assassin (a3f76c99-b608-425e-83ca-675acb7c2693)
//!  21. `draw` (`C21DrawSpec`) - Akroma's Blessing (a3fc6888-0a4b-4e1d-b709-042b8b6b1a04)
//!  22. `destroy_targets` (`C22DestroyTargetsSpec`) - Commander Sofia Daguerre (a3fdb633-7fe9-4e72-a3a3-aa17b6f17864)
//!  23. `offer_soulbond_pair` (`C23OfferSoulbondPairSpec`) - Breathkeeper Seraph (a41e632f-9d36-44d2-b1dd-e17df0d2486e)
//!  24. `self_zone_move` (`C24SelfZoneMoveSpec`) - Durable Coilbug (a421582a-f673-4f43-beb5-28ee785da11e)
//!  25. `offer_optional_effect` (`C25OfferOptionalEffectSpec`) - Crawling Infestation (a42262b8-8a26-4570-a6ee-24b239d095fc)
//!  26. `damage_fixed_set` (`C26DamageFixedSetSpec`) - Themberchaud (a422a5b0-1aff-4d07-bcc5-edfbda09dc44)
//!  27. `move` (`C27MoveSpec`) - Golgari Thug (a426a258-fd8b-489c-8642-9868ee47de85)
//!  28. `return_graveyard_card_to_owner_hand` (`C28ReturnGraveyardCardToOwnerHandSpec`) - Possessed Skaab (a42b567d-6bfc-49e7-8f91-917e2bb3046c)
//!  29. `damage_fixed_set` (`C29DamageFixedSetSpec`) - Shower of Sparks (a43500ed-4aa6-49de-8a6e-a1781301b108)
//!  30. `double_counters_on_targets` (`C30DoubleCountersOnTargetsSpec`) - Gilder Bairn (a4441c7d-e22a-4e19-8365-34d52da9fe86)
//!  31. `life` (`C31LifeSpec`) - Teething Wurmlet (a44ceede-9934-4d4e-8b8c-e087b3ef74d4)
//!  32. `choose_owner_library_position` (`C32ChooseOwnerLibraryPositionSpec`) - Dire Downdraft (a45065e9-951a-4c6d-80b6-bd86a49f7439)
//!  33. `first_exile_cast_cascade_grant_v1` (`C33FirstExileCastCascadeGrantV1Spec`) - Wild-Magic Sorcerer (a450ef56-8511-43e0-bdca-0c25f54ba338)
//!  34. `counter_stack_target` (`C34CounterStackTargetSpec`) - Wash Away (a4630da0-fe9b-4ead-9621-eac4b7825c35)
//!  35. `protection_from_everything_until_next_turn` (`C35ProtectionFromEverythingUntilNextTurnSpec`) - The Stasis Coffin (a46bfaf5-e631-4603-850a-f0074395b2f5)
//!  36. `static_toughness_assignment_v1` (`C36StaticToughnessAssignmentV1Spec`) - Doran, the Siege Tower (a46d96d9-8e59-4777-8208-7730b9e33240)
//!  37. `destroy` (`C37DestroySpec`) - Poison the Well (a47ae84f-dcbc-4a60-9266-c1a02f92e7f8)
//!  38. `draw` (`C38DrawSpec`) - Fixer, Techno Terror (a47b71df-9357-4118-90c0-f86fca6d362b)
//!  39. `place_counters` (`C39PlaceCountersSpec`) - Domri's Ambush (a481f910-59a8-48b0-a8e4-c24675e1a67d)
//!  40. `move_public_zone_set` (`C40MovePublicZoneSetSpec`) - Stonespeaker Crystal (a494fcee-6885-434c-aad5-6f83640c4472)
//!  41. `damage` (`C41DamageSpec`) - Murderous Redcap (a498bc70-36e7-4454-bc44-906893df38b8)
//!  42. `delayed_trigger` (`C42DelayedTriggerSpec`) - Dual Strike (a498ca5f-7743-47b7-a57a-471efa1a99e8)
//!  43. `discover` (`C43DiscoverSpec`) - Hit the Mother Lode (a49900b3-cc34-428f-806d-71861dc8059d)
//!  44. `modify_stats_until_end_of_turn` (`C44ModifyStatsUntilEndOfTurnSpec`) - Pia, Determined Rebuilder (a49c0c64-ea87-44f4-9acf-e7181962aeb2)
//!  45. `offer_optional_mana_payment` (`C45OfferOptionalManaPaymentSpec`) - Glaciers (a4a9c2bb-e6d0-4665-8b2f-e90c78784303)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_28;`
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route through `super::w8_bulk_2_9_28::dispatch_w8_bulk_2_9_28`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_28_SCHEMA_VERSION: u16 = 6;

const K01_TAP_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K02_TAP_FOR_MANA_PRODUCTION_MULTIPLIER_V1_EXACT_KEYS: &[&str] = &["ability_id", "op", "schema_version"];
const K03_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K04_SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped"];
const K05_FIXED_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["life_result", "op", "player", "schema_version"];
const K06_REANIMATE_EXACT_KEYS: &[&str] = &["attachment_return", "op", "phase", "schema_version", "source"];
const K07_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K08_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["condition", "condition_target", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version", "target_binding"];
const K09_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K10_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K11_EXTORT_EXACT_KEYS: &[&str] = &["op", "player", "schema_version", "source", "stage"];
const K12_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability_id", "op", "schema_version"];
const K13_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS: &[&str] = &["card", "exile_on_graveyard", "op", "owned_trigger_cast_scope", "owner_relation", "player"];
const K14_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["card", "op"];
const K15_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability_id", "op", "schema_version"];
const K16_CHOOSE_OWNER_LIBRARY_POSITION_EXACT_KEYS: &[&str] = &["card", "op", "player", "schema_version"];
const K17_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K18_DISCARD_WHOLE_HANDS_EXACT_KEYS: &[&str] = &["actor", "op", "players"];
const K19_RETURN_LINKED_EXILE_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["ability_pair", "attack_return_linked_exile_version", "card_types_any", "op"];
const K20_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K21_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K22_DESTROY_TARGETS_EXACT_KEYS: &[&str] = &["cards", "followup", "maximum_targets", "op"];
const K23_OFFER_SOULBOND_PAIR_EXACT_KEYS: &[&str] = &["entered_identity", "entered_ref", "mode", "op", "player", "source_identity", "source_ref"];
const K24_SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped"];
const K25_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K26_DAMAGE_FIXED_SET_EXACT_KEYS: &[&str] = &["amount", "groups", "op", "source"];
const K27_MOVE_EXACT_KEYS: &[&str] = &["card", "destination", "op", "position"];
const K28_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["card", "op"];
const K29_DAMAGE_FIXED_SET_EXACT_KEYS: &[&str] = &["amount", "fixed_target_role_damage", "op", "source"];
const K30_DOUBLE_COUNTERS_ON_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op", "schema_version", "source"];
const K31_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K32_CHOOSE_OWNER_LIBRARY_POSITION_EXACT_KEYS: &[&str] = &["card", "op", "player", "schema_version"];
const K33_FIRST_EXILE_CAST_CASCADE_GRANT_V1_EXACT_KEYS: &[&str] = &["ability_id", "op", "schema_version"];
const K34_COUNTER_STACK_TARGET_EXACT_KEYS: &[&str] = &["op", "stack"];
const K35_PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_EXACT_KEYS: &[&str] = &["op", "player", "schema_version", "source"];
const K36_STATIC_TOUGHNESS_ASSIGNMENT_V1_EXACT_KEYS: &[&str] = &["ability_id", "op", "schema_version"];
const K37_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K38_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K39_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K40_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K41_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K42_DELAYED_TRIGGER_EXACT_KEYS: &[&str] = &["controller", "next_cast_copy", "op"];
const K43_DISCOVER_EXACT_KEYS: &[&str] = &["amount", "op", "player", "schema_version"];
const K44_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K45_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];

fn has_exact_keys(obj: &Map<String, Value>, expected: &[&str]) -> bool {
    obj.len() == expected.len() && expected.iter().all(|key| obj.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C01TapTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C02TapForManaProductionMultiplierV1Spec {
    pub ability_id: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C03OfferOptionalEffectSpec {
    pub effects: Vec<Value>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C04SelfZoneMoveSpec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C05FixedLibrarySelectionSpec {
    pub life_result: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C06ReanimateSpecAttachmentReturn {
    pub graveyard_scope: String,
    pub schema_version: i64,
    pub timing: String,
    pub transformed: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C06ReanimateSpec {
    pub attachment_return: C06ReanimateSpecAttachmentReturn,
    pub op: String,
    pub phase: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C07ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<String>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C08ApplyIfPublicConditionSpecCondition {
    pub kind: String,
    pub queries_any: Vec<Value>,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C08ApplyIfPublicConditionSpecTargetBinding {
    pub categories: Vec<String>,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C08ApplyIfPublicConditionSpec {
    pub condition: C08ApplyIfPublicConditionSpecCondition,
    pub condition_target: String,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<Value>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
    pub target_binding: C08ApplyIfPublicConditionSpecTargetBinding,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C10DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C11ExtortSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
    pub stage: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12ActivatedManaRestrictedFixedOutputV1Spec {
    pub ability_id: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C13CastTargetedGraveyardSpellSpec {
    pub card: String,
    pub exile_on_graveyard: bool,
    pub op: String,
    pub owned_trigger_cast_scope: String,
    pub owner_relation: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C14ReturnGraveyardCardToOwnerHandSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C15ActivatedManaFixedOutputV1Spec {
    pub ability_id: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C16ChooseOwnerLibraryPositionSpecPlayer {
    pub index: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C16ChooseOwnerLibraryPositionSpec {
    pub card: String,
    pub op: String,
    pub player: C16ChooseOwnerLibraryPositionSpecPlayer,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C17DrawSpecCountAmount {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: Map<String, Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C17DrawSpecCount {
    pub amount: C17DrawSpecCountAmount,
    pub kind: String,
    pub schema_version: i64,
    pub target_index: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C17DrawSpec {
    pub count: C17DrawSpecCount,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18DiscardWholeHandsSpec {
    pub actor: String,
    pub op: String,
    pub players: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C19ReturnLinkedExileToOwnerHandSpec {
    pub ability_pair: String,
    pub attack_return_linked_exile_version: i64,
    pub card_types_any: Vec<String>,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C20PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C21DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C22DestroyTargetsSpecFollowupToken {
    pub characteristics: Map<String, Value>,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C22DestroyTargetsSpecFollowup {
    pub schema_version: i64,
    pub token: C22DestroyTargetsSpecFollowupToken,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C22DestroyTargetsSpec {
    pub cards: String,
    pub followup: C22DestroyTargetsSpecFollowup,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C23OfferSoulbondPairSpec {
    pub entered_identity: String,
    pub entered_ref: String,
    pub mode: String,
    pub op: String,
    pub player: String,
    pub source_identity: String,
    pub source_ref: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C24SelfZoneMoveSpec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C25OfferOptionalEffectSpec {
    pub effects: Vec<Value>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26DamageFixedSetSpecAmountQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: Map<String, Value>,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26DamageFixedSetSpecAmount {
    pub binding_id: String,
    pub coefficient: i64,
    pub kind: String,
    pub quantity: C26DamageFixedSetSpecAmountQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26DamageFixedSetSpec {
    pub amount: C26DamageFixedSetSpecAmount,
    pub groups: Vec<Value>,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C27MoveSpec {
    pub card: String,
    pub destination: String,
    pub op: String,
    pub position: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C28ReturnGraveyardCardToOwnerHandSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C29DamageFixedSetSpecFixedTargetRoleDamage {
    pub amounts: Vec<i64>,
    pub maximums: Vec<i64>,
    pub minimums: Vec<i64>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C29DamageFixedSetSpec {
    pub amount: i64,
    pub fixed_target_role_damage: C29DamageFixedSetSpecFixedTargetRoleDamage,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C30DoubleCountersOnTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C31LifeSpec {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C32ChooseOwnerLibraryPositionSpecPlayer {
    pub index: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C32ChooseOwnerLibraryPositionSpec {
    pub card: String,
    pub op: String,
    pub player: C32ChooseOwnerLibraryPositionSpecPlayer,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C33FirstExileCastCascadeGrantV1Spec {
    pub ability_id: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C34CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C35ProtectionFromEverythingUntilNextTurnSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C36StaticToughnessAssignmentV1Spec {
    pub ability_id: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C37DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C38DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C39PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C40MovePublicZoneSetSpecSetQuery {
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
pub struct C40MovePublicZoneSetSpecSet {
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: C40MovePublicZoneSetSpecSetQuery,
    pub relation_axis: String,
    pub schema_version: i64,
    pub seat_relation: String,
    pub target_seat: Option<Value>,
    pub target_seats: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C40MovePublicZoneSetSpec {
    pub op: String,
    pub set: C40MovePublicZoneSetSpecSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C41DamageSpecAmount {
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
pub struct C41DamageSpec {
    pub amount: C41DamageSpecAmount,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42DelayedTriggerSpecNextCastCopy {
    pub copies: i64,
    pub maximum_mana_value: i64,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42DelayedTriggerSpec {
    pub controller: String,
    pub next_cast_copy: C42DelayedTriggerSpecNextCastCopy,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C43DiscoverSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C44ModifyStatsUntilEndOfTurnSpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: Map<String, Value>,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C44ModifyStatsUntilEndOfTurnSpecPower {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: C44ModifyStatsUntilEndOfTurnSpecPowerQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C44ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: C44ModifyStatsUntilEndOfTurnSpecPower,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C45OfferOptionalManaPaymentSpecPaymentRequirements {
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
pub struct C45OfferOptionalManaPaymentSpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: C45OfferOptionalManaPaymentSpecPaymentRequirements,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C45OfferOptionalManaPaymentSpec {
    pub op: String,
    pub payment: C45OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

// ---------------------------------------------------------------------------
// Strict Spec Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_c01_tap_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C01TapTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c01_tap_targets: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c01_tap_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_TAP_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c01_tap_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_TAP_TARGETS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c01_tap_targets: missing string op"))?;
    if op_value != "tap_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c01_tap_targets: expected op tap_targets, got {op_value}"
        )));
    }
    serde_json::from_value::<C01TapTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c01_tap_targets: invalid spec: {err}"))
    })
}

pub fn parse_c02_tap_for_mana_production_multiplier_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C02TapForManaProductionMultiplierV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c02_tap_for_mana_production_multiplier_v1: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c02_tap_for_mana_production_multiplier_v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_TAP_FOR_MANA_PRODUCTION_MULTIPLIER_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c02_tap_for_mana_production_multiplier_v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_TAP_FOR_MANA_PRODUCTION_MULTIPLIER_V1_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c02_tap_for_mana_production_multiplier_v1: missing string op"))?;
    if op_value != "tap_for_mana_production_multiplier_v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c02_tap_for_mana_production_multiplier_v1: expected op tap_for_mana_production_multiplier_v1, got {op_value}"
        )));
    }
    serde_json::from_value::<C02TapForManaProductionMultiplierV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c02_tap_for_mana_production_multiplier_v1: invalid spec: {err}"))
    })
}

pub fn parse_c03_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C03OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c03_offer_optional_effect: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c03_offer_optional_effect: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c03_offer_optional_effect: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_OFFER_OPTIONAL_EFFECT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c03_offer_optional_effect: missing string op"))?;
    if op_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c03_offer_optional_effect: expected op offer_optional_effect, got {op_value}"
        )));
    }
    serde_json::from_value::<C03OfferOptionalEffectSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c03_offer_optional_effect: invalid spec: {err}"))
    })
}

pub fn parse_c04_self_zone_move_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C04SelfZoneMoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c04_self_zone_move: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c04_self_zone_move: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_SELF_ZONE_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c04_self_zone_move: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_SELF_ZONE_MOVE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c04_self_zone_move: missing string op"))?;
    if op_value != "self_zone_move" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c04_self_zone_move: expected op self_zone_move, got {op_value}"
        )));
    }
    serde_json::from_value::<C04SelfZoneMoveSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c04_self_zone_move: invalid spec: {err}"))
    })
}

pub fn parse_c05_fixed_library_selection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C05FixedLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c05_fixed_library_selection: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c05_fixed_library_selection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_FIXED_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c05_fixed_library_selection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_FIXED_LIBRARY_SELECTION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c05_fixed_library_selection: missing string op"))?;
    if op_value != "fixed_library_selection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c05_fixed_library_selection: expected op fixed_library_selection, got {op_value}"
        )));
    }
    serde_json::from_value::<C05FixedLibrarySelectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c05_fixed_library_selection: invalid spec: {err}"))
    })
}

pub fn parse_c06_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C06ReanimateSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c06_reanimate: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c06_reanimate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c06_reanimate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_REANIMATE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c06_reanimate: missing string op"))?;
    if op_value != "reanimate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c06_reanimate: expected op reanimate, got {op_value}"
        )));
    }
    serde_json::from_value::<C06ReanimateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c06_reanimate: invalid spec: {err}"))
    })
}

pub fn parse_c07_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C07ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c07_apply_source_characteristics_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c07_apply_source_characteristics_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c07_apply_source_characteristics_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c07_apply_source_characteristics_until_end_of_turn: missing string op"))?;
    if op_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c07_apply_source_characteristics_until_end_of_turn: expected op apply_source_characteristics_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<C07ApplySourceCharacteristicsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c07_apply_source_characteristics_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_c08_apply_if_public_condition_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C08ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c08_apply_if_public_condition: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c08_apply_if_public_condition: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c08_apply_if_public_condition: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c08_apply_if_public_condition: missing string op"))?;
    if op_value != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c08_apply_if_public_condition: expected op apply_if_public_condition, got {op_value}"
        )));
    }
    serde_json::from_value::<C08ApplyIfPublicConditionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c08_apply_if_public_condition: invalid spec: {err}"))
    })
}

pub fn parse_c09_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C09PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c09_place_counters: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c09_place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c09_place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c09_place_counters: missing string op"))?;
    if op_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c09_place_counters: expected op place_counters, got {op_value}"
        )));
    }
    serde_json::from_value::<C09PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c09_place_counters: invalid spec: {err}"))
    })
}

pub fn parse_c10_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C10DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c10_damage: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c10_damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c10_damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_DAMAGE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c10_damage: missing string op"))?;
    if op_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c10_damage: expected op damage, got {op_value}"
        )));
    }
    serde_json::from_value::<C10DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c10_damage: invalid spec: {err}"))
    })
}

pub fn parse_c11_extort_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C11ExtortSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c11_extort: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c11_extort: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_EXTORT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c11_extort: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_EXTORT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c11_extort: missing string op"))?;
    if op_value != "extort" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c11_extort: expected op extort, got {op_value}"
        )));
    }
    serde_json::from_value::<C11ExtortSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c11_extort: invalid spec: {err}"))
    })
}

pub fn parse_c12_activated_mana_restricted_fixed_output_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C12ActivatedManaRestrictedFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c12_activated_mana_restricted_fixed_output_v1: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c12_activated_mana_restricted_fixed_output_v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c12_activated_mana_restricted_fixed_output_v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c12_activated_mana_restricted_fixed_output_v1: missing string op"))?;
    if op_value != "activated_mana_restricted_fixed_output_v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c12_activated_mana_restricted_fixed_output_v1: expected op activated_mana_restricted_fixed_output_v1, got {op_value}"
        )));
    }
    serde_json::from_value::<C12ActivatedManaRestrictedFixedOutputV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c12_activated_mana_restricted_fixed_output_v1: invalid spec: {err}"))
    })
}

pub fn parse_c13_cast_targeted_graveyard_spell_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C13CastTargetedGraveyardSpellSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c13_cast_targeted_graveyard_spell: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c13_cast_targeted_graveyard_spell: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c13_cast_targeted_graveyard_spell: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c13_cast_targeted_graveyard_spell: missing string op"))?;
    if op_value != "cast_targeted_graveyard_spell" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c13_cast_targeted_graveyard_spell: expected op cast_targeted_graveyard_spell, got {op_value}"
        )));
    }
    serde_json::from_value::<C13CastTargetedGraveyardSpellSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c13_cast_targeted_graveyard_spell: invalid spec: {err}"))
    })
}

pub fn parse_c14_return_graveyard_card_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C14ReturnGraveyardCardToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c14_return_graveyard_card_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c14_return_graveyard_card_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c14_return_graveyard_card_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c14_return_graveyard_card_to_owner_hand: missing string op"))?;
    if op_value != "return_graveyard_card_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c14_return_graveyard_card_to_owner_hand: expected op return_graveyard_card_to_owner_hand, got {op_value}"
        )));
    }
    serde_json::from_value::<C14ReturnGraveyardCardToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c14_return_graveyard_card_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_c15_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C15ActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c15_activated_mana_fixed_output_v1: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c15_activated_mana_fixed_output_v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c15_activated_mana_fixed_output_v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c15_activated_mana_fixed_output_v1: missing string op"))?;
    if op_value != "activated_mana_fixed_output_v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c15_activated_mana_fixed_output_v1: expected op activated_mana_fixed_output_v1, got {op_value}"
        )));
    }
    serde_json::from_value::<C15ActivatedManaFixedOutputV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c15_activated_mana_fixed_output_v1: invalid spec: {err}"))
    })
}

pub fn parse_c16_choose_owner_library_position_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C16ChooseOwnerLibraryPositionSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c16_choose_owner_library_position: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c16_choose_owner_library_position: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_CHOOSE_OWNER_LIBRARY_POSITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c16_choose_owner_library_position: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_CHOOSE_OWNER_LIBRARY_POSITION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c16_choose_owner_library_position: missing string op"))?;
    if op_value != "choose_owner_library_position" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c16_choose_owner_library_position: expected op choose_owner_library_position, got {op_value}"
        )));
    }
    serde_json::from_value::<C16ChooseOwnerLibraryPositionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c16_choose_owner_library_position: invalid spec: {err}"))
    })
}

pub fn parse_c17_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C17DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c17_draw: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c17_draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c17_draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_DRAW_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c17_draw: missing string op"))?;
    if op_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c17_draw: expected op draw, got {op_value}"
        )));
    }
    serde_json::from_value::<C17DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c17_draw: invalid spec: {err}"))
    })
}

pub fn parse_c18_discard_whole_hands_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C18DiscardWholeHandsSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c18_discard_whole_hands: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c18_discard_whole_hands: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_DISCARD_WHOLE_HANDS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c18_discard_whole_hands: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_DISCARD_WHOLE_HANDS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c18_discard_whole_hands: missing string op"))?;
    if op_value != "discard_whole_hands" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c18_discard_whole_hands: expected op discard_whole_hands, got {op_value}"
        )));
    }
    serde_json::from_value::<C18DiscardWholeHandsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c18_discard_whole_hands: invalid spec: {err}"))
    })
}

pub fn parse_c19_return_linked_exile_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C19ReturnLinkedExileToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c19_return_linked_exile_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c19_return_linked_exile_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_RETURN_LINKED_EXILE_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c19_return_linked_exile_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_RETURN_LINKED_EXILE_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c19_return_linked_exile_to_owner_hand: missing string op"))?;
    if op_value != "return_linked_exile_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c19_return_linked_exile_to_owner_hand: expected op return_linked_exile_to_owner_hand, got {op_value}"
        )));
    }
    serde_json::from_value::<C19ReturnLinkedExileToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c19_return_linked_exile_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_c20_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C20PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c20_place_counters: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c20_place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c20_place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c20_place_counters: missing string op"))?;
    if op_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c20_place_counters: expected op place_counters, got {op_value}"
        )));
    }
    serde_json::from_value::<C20PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c20_place_counters: invalid spec: {err}"))
    })
}

pub fn parse_c21_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C21DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c21_draw: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c21_draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c21_draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_DRAW_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c21_draw: missing string op"))?;
    if op_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c21_draw: expected op draw, got {op_value}"
        )));
    }
    serde_json::from_value::<C21DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c21_draw: invalid spec: {err}"))
    })
}

pub fn parse_c22_destroy_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C22DestroyTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c22_destroy_targets: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c22_destroy_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_DESTROY_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c22_destroy_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_DESTROY_TARGETS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c22_destroy_targets: missing string op"))?;
    if op_value != "destroy_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c22_destroy_targets: expected op destroy_targets, got {op_value}"
        )));
    }
    serde_json::from_value::<C22DestroyTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c22_destroy_targets: invalid spec: {err}"))
    })
}

pub fn parse_c23_offer_soulbond_pair_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C23OfferSoulbondPairSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c23_offer_soulbond_pair: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c23_offer_soulbond_pair: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_OFFER_SOULBOND_PAIR_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c23_offer_soulbond_pair: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_OFFER_SOULBOND_PAIR_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c23_offer_soulbond_pair: missing string op"))?;
    if op_value != "offer_soulbond_pair" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c23_offer_soulbond_pair: expected op offer_soulbond_pair, got {op_value}"
        )));
    }
    serde_json::from_value::<C23OfferSoulbondPairSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c23_offer_soulbond_pair: invalid spec: {err}"))
    })
}

pub fn parse_c24_self_zone_move_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C24SelfZoneMoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c24_self_zone_move: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c24_self_zone_move: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_SELF_ZONE_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c24_self_zone_move: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_SELF_ZONE_MOVE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c24_self_zone_move: missing string op"))?;
    if op_value != "self_zone_move" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c24_self_zone_move: expected op self_zone_move, got {op_value}"
        )));
    }
    serde_json::from_value::<C24SelfZoneMoveSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c24_self_zone_move: invalid spec: {err}"))
    })
}

pub fn parse_c25_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C25OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c25_offer_optional_effect: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c25_offer_optional_effect: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c25_offer_optional_effect: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_OFFER_OPTIONAL_EFFECT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c25_offer_optional_effect: missing string op"))?;
    if op_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c25_offer_optional_effect: expected op offer_optional_effect, got {op_value}"
        )));
    }
    serde_json::from_value::<C25OfferOptionalEffectSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c25_offer_optional_effect: invalid spec: {err}"))
    })
}

pub fn parse_c26_damage_fixed_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C26DamageFixedSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c26_damage_fixed_set: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c26_damage_fixed_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_DAMAGE_FIXED_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c26_damage_fixed_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_DAMAGE_FIXED_SET_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c26_damage_fixed_set: missing string op"))?;
    if op_value != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c26_damage_fixed_set: expected op damage_fixed_set, got {op_value}"
        )));
    }
    serde_json::from_value::<C26DamageFixedSetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c26_damage_fixed_set: invalid spec: {err}"))
    })
}

pub fn parse_c27_move_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C27MoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c27_move: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c27_move: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c27_move: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_MOVE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c27_move: missing string op"))?;
    if op_value != "move" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c27_move: expected op move, got {op_value}"
        )));
    }
    serde_json::from_value::<C27MoveSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c27_move: invalid spec: {err}"))
    })
}

pub fn parse_c28_return_graveyard_card_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C28ReturnGraveyardCardToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c28_return_graveyard_card_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c28_return_graveyard_card_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c28_return_graveyard_card_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c28_return_graveyard_card_to_owner_hand: missing string op"))?;
    if op_value != "return_graveyard_card_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c28_return_graveyard_card_to_owner_hand: expected op return_graveyard_card_to_owner_hand, got {op_value}"
        )));
    }
    serde_json::from_value::<C28ReturnGraveyardCardToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c28_return_graveyard_card_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_c29_damage_fixed_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C29DamageFixedSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c29_damage_fixed_set: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c29_damage_fixed_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_DAMAGE_FIXED_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c29_damage_fixed_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_DAMAGE_FIXED_SET_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c29_damage_fixed_set: missing string op"))?;
    if op_value != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c29_damage_fixed_set: expected op damage_fixed_set, got {op_value}"
        )));
    }
    serde_json::from_value::<C29DamageFixedSetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c29_damage_fixed_set: invalid spec: {err}"))
    })
}

pub fn parse_c30_double_counters_on_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C30DoubleCountersOnTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c30_double_counters_on_targets: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c30_double_counters_on_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_DOUBLE_COUNTERS_ON_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c30_double_counters_on_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_DOUBLE_COUNTERS_ON_TARGETS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c30_double_counters_on_targets: missing string op"))?;
    if op_value != "double_counters_on_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c30_double_counters_on_targets: expected op double_counters_on_targets, got {op_value}"
        )));
    }
    serde_json::from_value::<C30DoubleCountersOnTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c30_double_counters_on_targets: invalid spec: {err}"))
    })
}

pub fn parse_c31_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C31LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c31_life: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c31_life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c31_life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_LIFE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c31_life: missing string op"))?;
    if op_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c31_life: expected op life, got {op_value}"
        )));
    }
    serde_json::from_value::<C31LifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c31_life: invalid spec: {err}"))
    })
}

pub fn parse_c32_choose_owner_library_position_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C32ChooseOwnerLibraryPositionSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c32_choose_owner_library_position: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c32_choose_owner_library_position: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_CHOOSE_OWNER_LIBRARY_POSITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c32_choose_owner_library_position: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_CHOOSE_OWNER_LIBRARY_POSITION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c32_choose_owner_library_position: missing string op"))?;
    if op_value != "choose_owner_library_position" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c32_choose_owner_library_position: expected op choose_owner_library_position, got {op_value}"
        )));
    }
    serde_json::from_value::<C32ChooseOwnerLibraryPositionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c32_choose_owner_library_position: invalid spec: {err}"))
    })
}

pub fn parse_c33_first_exile_cast_cascade_grant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C33FirstExileCastCascadeGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c33_first_exile_cast_cascade_grant_v1: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c33_first_exile_cast_cascade_grant_v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_FIRST_EXILE_CAST_CASCADE_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c33_first_exile_cast_cascade_grant_v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_FIRST_EXILE_CAST_CASCADE_GRANT_V1_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c33_first_exile_cast_cascade_grant_v1: missing string op"))?;
    if op_value != "first_exile_cast_cascade_grant_v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c33_first_exile_cast_cascade_grant_v1: expected op first_exile_cast_cascade_grant_v1, got {op_value}"
        )));
    }
    serde_json::from_value::<C33FirstExileCastCascadeGrantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c33_first_exile_cast_cascade_grant_v1: invalid spec: {err}"))
    })
}

pub fn parse_c34_counter_stack_target_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C34CounterStackTargetSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c34_counter_stack_target: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c34_counter_stack_target: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_COUNTER_STACK_TARGET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c34_counter_stack_target: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_COUNTER_STACK_TARGET_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c34_counter_stack_target: missing string op"))?;
    if op_value != "counter_stack_target" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c34_counter_stack_target: expected op counter_stack_target, got {op_value}"
        )));
    }
    serde_json::from_value::<C34CounterStackTargetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c34_counter_stack_target: invalid spec: {err}"))
    })
}

pub fn parse_c35_protection_from_everything_until_next_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C35ProtectionFromEverythingUntilNextTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c35_protection_from_everything_until_next_turn: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c35_protection_from_everything_until_next_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c35_protection_from_everything_until_next_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c35_protection_from_everything_until_next_turn: missing string op"))?;
    if op_value != "protection_from_everything_until_next_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c35_protection_from_everything_until_next_turn: expected op protection_from_everything_until_next_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<C35ProtectionFromEverythingUntilNextTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c35_protection_from_everything_until_next_turn: invalid spec: {err}"))
    })
}

pub fn parse_c36_static_toughness_assignment_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C36StaticToughnessAssignmentV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c36_static_toughness_assignment_v1: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c36_static_toughness_assignment_v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_STATIC_TOUGHNESS_ASSIGNMENT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c36_static_toughness_assignment_v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_STATIC_TOUGHNESS_ASSIGNMENT_V1_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c36_static_toughness_assignment_v1: missing string op"))?;
    if op_value != "static_toughness_assignment_v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c36_static_toughness_assignment_v1: expected op static_toughness_assignment_v1, got {op_value}"
        )));
    }
    serde_json::from_value::<C36StaticToughnessAssignmentV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c36_static_toughness_assignment_v1: invalid spec: {err}"))
    })
}

pub fn parse_c37_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C37DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c37_destroy: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c37_destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c37_destroy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_DESTROY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c37_destroy: missing string op"))?;
    if op_value != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c37_destroy: expected op destroy, got {op_value}"
        )));
    }
    serde_json::from_value::<C37DestroySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c37_destroy: invalid spec: {err}"))
    })
}

pub fn parse_c38_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C38DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c38_draw: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c38_draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c38_draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_DRAW_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c38_draw: missing string op"))?;
    if op_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c38_draw: expected op draw, got {op_value}"
        )));
    }
    serde_json::from_value::<C38DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c38_draw: invalid spec: {err}"))
    })
}

pub fn parse_c39_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C39PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c39_place_counters: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c39_place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c39_place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c39_place_counters: missing string op"))?;
    if op_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c39_place_counters: expected op place_counters, got {op_value}"
        )));
    }
    serde_json::from_value::<C39PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c39_place_counters: invalid spec: {err}"))
    })
}

pub fn parse_c40_move_public_zone_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C40MovePublicZoneSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c40_move_public_zone_set: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c40_move_public_zone_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c40_move_public_zone_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c40_move_public_zone_set: missing string op"))?;
    if op_value != "move_public_zone_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c40_move_public_zone_set: expected op move_public_zone_set, got {op_value}"
        )));
    }
    serde_json::from_value::<C40MovePublicZoneSetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c40_move_public_zone_set: invalid spec: {err}"))
    })
}

pub fn parse_c41_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C41DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c41_damage: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c41_damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c41_damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_DAMAGE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c41_damage: missing string op"))?;
    if op_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c41_damage: expected op damage, got {op_value}"
        )));
    }
    serde_json::from_value::<C41DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c41_damage: invalid spec: {err}"))
    })
}

pub fn parse_c42_delayed_trigger_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C42DelayedTriggerSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c42_delayed_trigger: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c42_delayed_trigger: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_DELAYED_TRIGGER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c42_delayed_trigger: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_DELAYED_TRIGGER_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c42_delayed_trigger: missing string op"))?;
    if op_value != "delayed_trigger" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c42_delayed_trigger: expected op delayed_trigger, got {op_value}"
        )));
    }
    serde_json::from_value::<C42DelayedTriggerSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c42_delayed_trigger: invalid spec: {err}"))
    })
}

pub fn parse_c43_discover_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C43DiscoverSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c43_discover: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c43_discover: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_DISCOVER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c43_discover: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_DISCOVER_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c43_discover: missing string op"))?;
    if op_value != "discover" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c43_discover: expected op discover, got {op_value}"
        )));
    }
    serde_json::from_value::<C43DiscoverSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c43_discover: invalid spec: {err}"))
    })
}

pub fn parse_c44_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C44ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c44_modify_stats_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c44_modify_stats_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c44_modify_stats_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c44_modify_stats_until_end_of_turn: missing string op"))?;
    if op_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c44_modify_stats_until_end_of_turn: expected op modify_stats_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<C44ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c44_modify_stats_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_c45_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C45OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c45_offer_optional_mana_payment: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_28::c45_offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c45_offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_28::c45_offer_optional_mana_payment: missing string op"))?;
    if op_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::c45_offer_optional_mana_payment: expected op offer_optional_mana_payment, got {op_value}"
        )));
    }
    serde_json::from_value::<C45OfferOptionalManaPaymentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_28::c45_offer_optional_mana_payment: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Unified Batch Dispatcher
// ---------------------------------------------------------------------------

pub fn dispatch_w8_bulk_2_9_28(
    schema_version: u16,
    dispatch_key: &str,
    node: &Value,
) -> LoweringResult<Value> {
    if schema_version < MIN_W8_BULK_2_9_28_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::dispatch: requires schema_version >= {MIN_W8_BULK_2_9_28_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    match dispatch_key {
        "c01:tap_targets" => serde_json::to_value(parse_c01_tap_targets_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c02:tap_for_mana_production_multiplier_v1" => serde_json::to_value(parse_c02_tap_for_mana_production_multiplier_v1_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c03:offer_optional_effect" => serde_json::to_value(parse_c03_offer_optional_effect_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c04:self_zone_move" => serde_json::to_value(parse_c04_self_zone_move_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c05:fixed_library_selection" => serde_json::to_value(parse_c05_fixed_library_selection_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c06:reanimate" => serde_json::to_value(parse_c06_reanimate_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c07:apply_source_characteristics_until_end_of_turn" => serde_json::to_value(parse_c07_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c08:apply_if_public_condition" => serde_json::to_value(parse_c08_apply_if_public_condition_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c09:place_counters" => serde_json::to_value(parse_c09_place_counters_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c10:damage" => serde_json::to_value(parse_c10_damage_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c11:extort" => serde_json::to_value(parse_c11_extort_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c12:activated_mana_restricted_fixed_output_v1" => serde_json::to_value(parse_c12_activated_mana_restricted_fixed_output_v1_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c13:cast_targeted_graveyard_spell" => serde_json::to_value(parse_c13_cast_targeted_graveyard_spell_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c14:return_graveyard_card_to_owner_hand" => serde_json::to_value(parse_c14_return_graveyard_card_to_owner_hand_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c15:activated_mana_fixed_output_v1" => serde_json::to_value(parse_c15_activated_mana_fixed_output_v1_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c16:choose_owner_library_position" => serde_json::to_value(parse_c16_choose_owner_library_position_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c17:draw" => serde_json::to_value(parse_c17_draw_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c18:discard_whole_hands" => serde_json::to_value(parse_c18_discard_whole_hands_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c19:return_linked_exile_to_owner_hand" => serde_json::to_value(parse_c19_return_linked_exile_to_owner_hand_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c20:place_counters" => serde_json::to_value(parse_c20_place_counters_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c21:draw" => serde_json::to_value(parse_c21_draw_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c22:destroy_targets" => serde_json::to_value(parse_c22_destroy_targets_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c23:offer_soulbond_pair" => serde_json::to_value(parse_c23_offer_soulbond_pair_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c24:self_zone_move" => serde_json::to_value(parse_c24_self_zone_move_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c25:offer_optional_effect" => serde_json::to_value(parse_c25_offer_optional_effect_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c26:damage_fixed_set" => serde_json::to_value(parse_c26_damage_fixed_set_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c27:move" => serde_json::to_value(parse_c27_move_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c28:return_graveyard_card_to_owner_hand" => serde_json::to_value(parse_c28_return_graveyard_card_to_owner_hand_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c29:damage_fixed_set" => serde_json::to_value(parse_c29_damage_fixed_set_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c30:double_counters_on_targets" => serde_json::to_value(parse_c30_double_counters_on_targets_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c31:life" => serde_json::to_value(parse_c31_life_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c32:choose_owner_library_position" => serde_json::to_value(parse_c32_choose_owner_library_position_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c33:first_exile_cast_cascade_grant_v1" => serde_json::to_value(parse_c33_first_exile_cast_cascade_grant_v1_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c34:counter_stack_target" => serde_json::to_value(parse_c34_counter_stack_target_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c35:protection_from_everything_until_next_turn" => serde_json::to_value(parse_c35_protection_from_everything_until_next_turn_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c36:static_toughness_assignment_v1" => serde_json::to_value(parse_c36_static_toughness_assignment_v1_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c37:destroy" => serde_json::to_value(parse_c37_destroy_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c38:draw" => serde_json::to_value(parse_c38_draw_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c39:place_counters" => serde_json::to_value(parse_c39_place_counters_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c40:move_public_zone_set" => serde_json::to_value(parse_c40_move_public_zone_set_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c41:damage" => serde_json::to_value(parse_c41_damage_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c42:delayed_trigger" => serde_json::to_value(parse_c42_delayed_trigger_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c43:discover" => serde_json::to_value(parse_c43_discover_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c44:modify_stats_until_end_of_turn" => serde_json::to_value(parse_c44_modify_stats_until_end_of_turn_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        "c45:offer_optional_mana_payment" => serde_json::to_value(parse_c45_offer_optional_mana_payment_spec(schema_version, node)?).map_err(|err| LoweringError::native(format!("w8_bulk_2_9_28::dispatch: serialize error: {err}"))),
        other => Err(LoweringError::native(format!(
            "w8_bulk_2_9_28::dispatch: unknown dispatch key {other}"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (real corpus payloads)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_group_01_to_05() {
        let n01: Value = serde_json::from_str("{\"cards\": \"$targets\", \"maximum_targets\": 1, \"op\": \"tap_targets\"}").expect("valid json");
        let s01 = parse_c01_tap_targets_spec(6, &n01).expect("tap_targets");
        assert_eq!(s01.op, "tap_targets");
        let n02: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"op\": \"tap_for_mana_production_multiplier_v1\", \"schema_version\": 6}").expect("valid json");
        let s02 = parse_c02_tap_for_mana_production_multiplier_v1_spec(6, &n02).expect("tap_for_mana_production_multiplier_v1");
        assert_eq!(s02.op, "tap_for_mana_production_multiplier_v1");
        let n03: Value = serde_json::from_str("{\"effects\": [{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false, \"triggered_graveyard_hand_version\": 1}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}").expect("valid json");
        let s03 = parse_c03_offer_optional_effect_spec(6, &n03).expect("offer_optional_effect");
        assert_eq!(s03.op, "offer_optional_effect");
        let n04: Value = serde_json::from_str("{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false}").expect("valid json");
        let s04 = parse_c04_self_zone_move_spec(6, &n04).expect("self_zone_move");
        assert_eq!(s04.op, "self_zone_move");
        let n05: Value = serde_json::from_str("{\"life_result\": \"drain_each_opponent\", \"op\": \"fixed_library_selection\", \"player\": \"$controller\", \"schema_version\": 31}").expect("valid json");
        let s05 = parse_c05_fixed_library_selection_spec(6, &n05).expect("fixed_library_selection");
        assert_eq!(s05.op, "fixed_library_selection");
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06: Value = serde_json::from_str("{\"attachment_return\": {\"graveyard_scope\": \"controller\", \"schema_version\": 1, \"timing\": \"immediate\", \"transformed\": false}, \"op\": \"reanimate\", \"phase\": \"start\", \"schema_version\": 7, \"source\": \"$attachment_departure.source\"}").expect("valid json");
        let s06 = parse_c06_reanimate_spec(6, &n06).expect("reanimate");
        assert_eq!(s06.op, "reanimate");
        let n07: Value = serde_json::from_str("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [\"First Strike\"], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 0, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 0}").expect("valid json");
        let s07 = parse_c07_apply_source_characteristics_until_end_of_turn_spec(6, &n07).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s07.op, "apply_source_characteristics_until_end_of_turn");
        let n08: Value = serde_json::from_str("{\"condition\": {\"kind\": \"current_target_replacement_condition\", \"queries_any\": [], \"schema_version\": 1, \"scope\": \"night\"}, \"condition_target\": \"$target.0\", \"effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -13, \"toughness\": -13}], \"mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -2, \"toughness\": -2}], \"otherwise_mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 17, \"target_binding\": {\"categories\": [\"permanent\"], \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}}").expect("valid json");
        let s08 = parse_c08_apply_if_public_condition_spec(6, &n08).expect("apply_if_public_condition");
        assert_eq!(s08.op, "apply_if_public_condition");
        let n09: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid json");
        let s09 = parse_c09_place_counters_spec(6, &n09).expect("place_counters");
        assert_eq!(s09.op, "place_counters");
        let n10: Value = serde_json::from_str("{\"amount\": 2, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$event.entry_object\"}").expect("valid json");
        let s10 = parse_c10_damage_spec(6, &n10).expect("damage");
        assert_eq!(s10.op, "damage");
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11: Value = serde_json::from_str("{\"op\": \"extort\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$source\", \"stage\": \"pay\"}").expect("valid json");
        let s11 = parse_c11_extort_spec(6, &n11).expect("extort");
        assert_eq!(s11.op, "extort");
        let n12: Value = serde_json::from_str("{\"ability_id\": \"ability:ab1\", \"op\": \"activated_mana_restricted_fixed_output_v1\", \"schema_version\": 6}").expect("valid json");
        let s12 = parse_c12_activated_mana_restricted_fixed_output_v1_spec(6, &n12).expect("activated_mana_restricted_fixed_output_v1");
        assert_eq!(s12.op, "activated_mana_restricted_fixed_output_v1");
        let n13: Value = serde_json::from_str("{\"card\": \"$target.0\", \"exile_on_graveyard\": true, \"op\": \"cast_targeted_graveyard_spell\", \"owned_trigger_cast_scope\": \"instant_sorcery\", \"owner_relation\": \"you\", \"player\": \"$controller\"}").expect("valid json");
        let s13 = parse_c13_cast_targeted_graveyard_spell_spec(6, &n13).expect("cast_targeted_graveyard_spell");
        assert_eq!(s13.op, "cast_targeted_graveyard_spell");
        let n14: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"return_graveyard_card_to_owner_hand\"}").expect("valid json");
        let s14 = parse_c14_return_graveyard_card_to_owner_hand_spec(6, &n14).expect("return_graveyard_card_to_owner_hand");
        assert_eq!(s14.op, "return_graveyard_card_to_owner_hand");
        let n15: Value = serde_json::from_str("{\"ability_id\": \"ability:ab1\", \"op\": \"activated_mana_fixed_output_v1\", \"schema_version\": 6}").expect("valid json");
        let s15 = parse_c15_activated_mana_fixed_output_v1_spec(6, &n15).expect("activated_mana_fixed_output_v1");
        assert_eq!(s15.op, "activated_mana_fixed_output_v1");
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"choose_owner_library_position\", \"player\": {\"index\": 0, \"kind\": \"target_owner_information\", \"schema_version\": 1}, \"schema_version\": 1}").expect("valid json");
        let s16 = parse_c16_choose_owner_library_position_spec(6, &n16).expect("choose_owner_library_position");
        assert_eq!(s16.op, "choose_owner_library_position");
        let n17: Value = serde_json::from_str("{\"count\": {\"amount\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": true, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"kind\": \"target_player_public_query_amount\", \"schema_version\": 1, \"target_index\": 0}, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("valid json");
        let s17 = parse_c17_draw_spec(6, &n17).expect("draw");
        assert_eq!(s17.op, "draw");
        let n18: Value = serde_json::from_str("{\"actor\": \"$controller\", \"op\": \"discard_whole_hands\", \"players\": \"all\"}").expect("valid json");
        let s18 = parse_c18_discard_whole_hands_spec(6, &n18).expect("discard_whole_hands");
        assert_eq!(s18.op, "discard_whole_hands");
        let n19: Value = serde_json::from_str("{\"ability_pair\": \"ability-exile:dd3121245e0245cd63d1eee3\", \"attack_return_linked_exile_version\": 1, \"card_types_any\": [\"instant\", \"sorcery\"], \"op\": \"return_linked_exile_to_owner_hand\"}").expect("valid json");
        let s19 = parse_c19_return_linked_exile_to_owner_hand_spec(6, &n19).expect("return_linked_exile_to_owner_hand");
        assert_eq!(s19.op, "return_linked_exile_to_owner_hand");
        let n20: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid json");
        let s20 = parse_c20_place_counters_spec(6, &n20).expect("place_counters");
        assert_eq!(s20.op, "place_counters");
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21: Value = serde_json::from_str("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("valid json");
        let s21 = parse_c21_draw_spec(6, &n21).expect("draw");
        assert_eq!(s21.op, "draw");
        let n22: Value = serde_json::from_str("{\"cards\": \"$targets\", \"followup\": {\"schema_version\": 3, \"token\": {\"characteristics\": {\"activated_ability_profile\": \"tap_sac_impulse_one_v1\", \"display_text\": \"{T}, Sacrifice this token: Exile the top card of your library. You may play that card this turn. Activate only as a sorcery.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Junk\"}, \"controller\": \"$controller\", \"name\": \"Junk Token\", \"op\": \"create_token\", \"quantity\": 1}}, \"maximum_targets\": 1, \"op\": \"destroy_targets\"}").expect("valid json");
        let s22 = parse_c22_destroy_targets_spec(6, &n22).expect("destroy_targets");
        assert_eq!(s22.op, "destroy_targets");
        let n23: Value = serde_json::from_str("{\"entered_identity\": \"$context.card_object_identity\", \"entered_ref\": \"$context.card\", \"mode\": \"other_entry\", \"op\": \"offer_soulbond_pair\", \"player\": \"$controller\", \"source_identity\": \"$context.source_logical_object_id\", \"source_ref\": \"$source\"}").expect("valid json");
        let s23 = parse_c23_offer_soulbond_pair_spec(6, &n23).expect("offer_soulbond_pair");
        assert_eq!(s23.op, "offer_soulbond_pair");
        let n24: Value = serde_json::from_str("{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false}").expect("valid json");
        let s24 = parse_c24_self_zone_move_spec(6, &n24).expect("self_zone_move");
        assert_eq!(s24.op, "self_zone_move");
        let n25: Value = serde_json::from_str("{\"effects\": [{\"count\": 2, \"op\": \"mill\", \"player\": \"$controller\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}").expect("valid json");
        let s25 = parse_c25_offer_optional_effect_spec(6, &n25).expect("offer_optional_effect");
        assert_eq!(s25.op, "offer_optional_effect");
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26: Value = serde_json::from_str("{\"amount\": {\"binding_id\": \"front:front:n2:x:cb1c4e3832a86b8481a2de71\", \"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"mountain\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 2}, \"groups\": [{\"controller_relation\": \"any\", \"exclude_source\": true, \"kind\": \"permanents\", \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [\"flying\"], \"known_to_actor\": null, \"minimum_color_count\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, {\"kind\": \"players\", \"relation\": \"all\"}], \"op\": \"damage_fixed_set\", \"source\": \"$source\"}").expect("valid json");
        let s26 = parse_c26_damage_fixed_set_spec(6, &n26).expect("damage_fixed_set");
        assert_eq!(s26.op, "damage_fixed_set");
        let n27: Value = serde_json::from_str("{\"card\": \"$target.0\", \"destination\": \"library\", \"op\": \"move\", \"position\": \"top\"}").expect("valid json");
        let s27 = parse_c27_move_spec(6, &n27).expect("move");
        assert_eq!(s27.op, "move");
        let n28: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"return_graveyard_card_to_owner_hand\"}").expect("valid json");
        let s28 = parse_c28_return_graveyard_card_to_owner_hand_spec(6, &n28).expect("return_graveyard_card_to_owner_hand");
        assert_eq!(s28.op, "return_graveyard_card_to_owner_hand");
        let n29: Value = serde_json::from_str("{\"amount\": 2, \"fixed_target_role_damage\": {\"amounts\": [1, 1], \"maximums\": [1, 1], \"minimums\": [1, 1], \"schema_version\": 1}, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}").expect("valid json");
        let s29 = parse_c29_damage_fixed_set_spec(6, &n29).expect("damage_fixed_set");
        assert_eq!(s29.op, "damage_fixed_set");
        let n30: Value = serde_json::from_str("{\"cards\": \"$targets\", \"maximum_targets\": 1, \"op\": \"double_counters_on_targets\", \"schema_version\": 1, \"source\": \"$source\"}").expect("valid json");
        let s30 = parse_c30_double_counters_on_targets_spec(6, &n30).expect("double_counters_on_targets");
        assert_eq!(s30.op, "double_counters_on_targets");
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31: Value = serde_json::from_str("{\"delta\": 1, \"op\": \"life\", \"player\": \"$controller\"}").expect("valid json");
        let s31 = parse_c31_life_spec(6, &n31).expect("life");
        assert_eq!(s31.op, "life");
        let n32: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"choose_owner_library_position\", \"player\": {\"index\": 0, \"kind\": \"target_owner_information\", \"schema_version\": 1}, \"schema_version\": 1}").expect("valid json");
        let s32 = parse_c32_choose_owner_library_position_spec(6, &n32).expect("choose_owner_library_position");
        assert_eq!(s32.op, "choose_owner_library_position");
        let n33: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"op\": \"first_exile_cast_cascade_grant_v1\", \"schema_version\": 6}").expect("valid json");
        let s33 = parse_c33_first_exile_cast_cascade_grant_v1_spec(6, &n33).expect("first_exile_cast_cascade_grant_v1");
        assert_eq!(s33.op, "first_exile_cast_cascade_grant_v1");
        let n34: Value = serde_json::from_str("{\"op\": \"counter_stack_target\", \"stack\": \"$target.0\"}").expect("valid json");
        let s34 = parse_c34_counter_stack_target_spec(6, &n34).expect("counter_stack_target");
        assert_eq!(s34.op, "counter_stack_target");
        let n35: Value = serde_json::from_str("{\"op\": \"protection_from_everything_until_next_turn\", \"player\": \"$controller\", \"schema_version\": 4, \"source\": \"$stack\"}").expect("valid json");
        let s35 = parse_c35_protection_from_everything_until_next_turn_spec(6, &n35).expect("protection_from_everything_until_next_turn");
        assert_eq!(s35.op, "protection_from_everything_until_next_turn");
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"op\": \"static_toughness_assignment_v1\", \"schema_version\": 6}").expect("valid json");
        let s36 = parse_c36_static_toughness_assignment_v1_spec(6, &n36).expect("static_toughness_assignment_v1");
        assert_eq!(s36.op, "static_toughness_assignment_v1");
        let n37: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"destroy\"}").expect("valid json");
        let s37 = parse_c37_destroy_spec(6, &n37).expect("destroy");
        assert_eq!(s37.op, "destroy");
        let n38: Value = serde_json::from_str("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("valid json");
        let s38 = parse_c38_draw_spec(6, &n38).expect("draw");
        assert_eq!(s38.op, "draw");
        let n39: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid json");
        let s39 = parse_c39_place_counters_spec(6, &n39).expect("place_counters");
        assert_eq!(s39.op, "place_counters");
        let n40: Value = serde_json::from_str("{\"op\": \"move_public_zone_set\", \"set\": {\"destination\": \"exile\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 1, \"seat_relation\": \"target_players\", \"target_seat\": null, \"target_seats\": \"$targets\"}, \"source\": \"$source\"}").expect("valid json");
        let s40 = parse_c40_move_public_zone_set_spec(6, &n40).expect("move_public_zone_set");
        assert_eq!(s40.op, "move_public_zone_set");
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41: Value = serde_json::from_str("{\"amount\": {\"binding_id\": null, \"characteristic\": \"power\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 1}, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}").expect("valid json");
        let s41 = parse_c41_damage_spec(6, &n41).expect("damage");
        assert_eq!(s41.op, "damage");
        let n42: Value = serde_json::from_str("{\"controller\": \"$controller\", \"next_cast_copy\": {\"copies\": 1, \"maximum_mana_value\": 4, \"schema_version\": 1, \"scope\": \"instant_or_sorcery\"}, \"op\": \"delayed_trigger\"}").expect("valid json");
        let s42 = parse_c42_delayed_trigger_spec(6, &n42).expect("delayed_trigger");
        assert_eq!(s42.op, "delayed_trigger");
        let n43: Value = serde_json::from_str("{\"amount\": 10, \"op\": \"discover\", \"player\": \"$controller\", \"schema_version\": 2}").expect("valid json");
        let s43 = parse_c43_discover_spec(6, &n43).expect("discover");
        assert_eq!(s43.op, "discover");
        let n44: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"artifact\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"toughness\": 0}").expect("valid json");
        let s44 = parse_c44_modify_stats_until_end_of_turn_spec(6, &n44).expect("modify_stats_until_end_of_turn");
        assert_eq!(s44.op, "modify_stats_until_end_of_turn");
        let n45: Value = serde_json::from_str("{\"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 1, \"W\": 1}, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 3, \"source\": \"$source.zone_object\"}").expect("valid json");
        let s45 = parse_c45_offer_optional_mana_payment_spec(6, &n45).expect("offer_optional_mana_payment");
        assert_eq!(s45.op, "offer_optional_mana_payment");
    }

    #[test]
    fn rejects_old_schema_unknown_keys_and_unknown_dispatch() {
        let valid: Value = serde_json::from_str("{\"cards\": \"$targets\", \"maximum_targets\": 1, \"op\": \"tap_targets\"}").expect("valid json");
        assert!(parse_c01_tap_targets_spec(5, &valid).is_err());
        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_c01_tap_targets_spec(6, &extra).is_err());
        assert!(dispatch_w8_bulk_2_9_28(5, "c01:any", &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_28(6, "c99:unknown", &valid).is_err());
    }
}
