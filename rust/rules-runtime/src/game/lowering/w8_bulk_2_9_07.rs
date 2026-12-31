//! W8_HOOKLIST:
//! Additive Wave 8V zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 07)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `0` or `1`,
//! sorted ascending and sliced `[45:90]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8v_06_bulk_2_9_07.json`).
//!
//! Covered families (45 total):
//!  1. `choose_objects` (011da9c5-aa8a-4fa0-b1f2-62b9f3760476) -> `ChooseObjectsSpec`
//!  2. `activation.catalog.pinned.v1` (011ff7a5-6bce-4784-a19b-e74f7b49b8f1) -> `ActivationCatalogPinnedV1Spec`
//!  3. `ability.activated.mana.fixed-output.v1` (0123b162-0413-4022-acc0-e5bd061d3fb4) -> `AbilityActivatedManaFixedOutputV1Spec`
//!  4. `offer_optional_mana_payment` (0124977f-06e6-430a-a874-f7d05883a97c) -> `OfferOptionalManaPaymentSpec`
//!  5. `reanimate` (0129ffe2-389f-4e05-8a04-96461bac39a5) -> `ReanimateSpec`
//!  6. `offer_optional_effect` (0131d2ac-d677-45fd-9729-a5428139cb5b) -> `OfferOptionalEffectSpec`
//!  7. `apply_source_characteristics_until_end_of_turn` (013a465b-7034-45fe-bf62-c3d273131ec5) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//!  8. `create_token` (01432542-2ea7-45bc-bc90-151516faee0e) -> `CreateTokenSpec`
//!  9. `creature_power_damage` (01499544-6850-49f0-a66e-113df19c4340) -> `CreaturePowerDamageSpec`
//! 10. `replacement.token.quantity.v1` (01546b7d-a233-4176-8843-d732074dc5b6) -> `ReplacementTokenQuantityV1Spec`
//! 11. `fixed-typed-effect-controller-spell-cast-trigger-v1` (0156c94b-e64c-49de-a46c-a203c5e05e98) -> `FixedTypedEffectControllerSpellCastTriggerV1Spec`
//! 12. `continuous.attached.fixed-characteristics.v1` (016a6ec3-f4f6-4b47-9931-e0b14a25bd5e) -> `ContinuousAttachedFixedCharacteristicsV1Spec`
//! 13. `replacement.explore.twice.v1` (0171861e-98d5-4e58-834f-899d8ad7acea) -> `ReplacementExploreTwiceV1Spec`
//! 14. `permission.cast.own-turn-creature-three-other-exile.v1` (0177b410-b559-491f-b393-ac3ed774653c) -> `PermissionCastOwnTurnCreatureThreeOtherExileV1Spec`
//! 15. `delayed_trigger` (01790829-cc03-430f-a899-2f274b7dbf62) -> `DelayedTriggerSpec`
//! 16. `action.draw.miracle-reveal.v1` (017aa9b3-a8ea-4588-9c50-e914a7d8e4ee) -> `ActionDrawMiracleRevealV1Spec`
//! 17. `place_counters` (017cadd8-55ee-497a-84d4-6535173bc1eb) -> `PlaceCountersSpec`
//! 18. `activation.catalog.pinned.v1` (01805d0d-3a72-4d26-9475-3e68c278b7fe) -> `ActivationCatalogPinnedV12Spec`
//! 19. `fixed_hand_inspection` (0180bed7-892a-4af9-ac4b-96c9cd4beb42) -> `FixedHandInspectionSpec`
//! 20. `place_counters` (0180c67b-c5c8-4a67-9562-d51f9e7ffff5) -> `PlaceCounters2Spec`
//! 21. `cabal_therapy_named_nonland_hand_discard` (018107d1-ebf7-4657-bc91-c8374af55cc5) -> `CabalTherapyNamedNonlandHandDiscardSpec`
//! 22. `offer_optional_effect` (018327d1-a3ba-4912-9c88-f0f0c54a1750) -> `OfferOptionalEffect2Spec`
//! 23. `ability.activated.unearth.v1` (0192ba05-6144-4fec-a803-462ecdf64195) -> `AbilityActivatedUnearthV1Spec`
//! 24. `ability.trigger.renown.v1` (019461d9-63ae-43d3-a9d4-bd745d0cf46c) -> `AbilityTriggerRenownV1Spec`
//! 25. `ability.static.declaration-restriction.v1` (01990628-12b4-49c9-af3d-03120891efc4) -> `AbilityStaticDeclarationRestrictionV1Spec`
//! 26. `activation.catalog.pinned.v1` (019aa6a6-7be8-4c3d-8f3e-4ccce2b9c3d3) -> `ActivationCatalogPinnedV13Spec`
//! 27. `activation.catalog.pinned.v1` (019d0013-52fd-4261-9cc8-7efcee5a4616) -> `ActivationCatalogPinnedV14Spec`
//! 28. `first_spell_reveal_top` (01a79429-7d57-4a51-9815-a20905ed4707) -> `FirstSpellRevealTopSpec`
//! 29. `continuous.anthem.subtype-goad.v1` (01b7ced9-5dcb-45ce-bcda-ffdc1afefb2a) -> `ContinuousAnthemSubtypeGoadV1Spec`
//! 30. `offer_optional_effect` (01bba3b8-6372-437e-ab34-ae2c8105cd28) -> `OfferOptionalEffect3Spec`
//! 31. `extort` (01becf76-aa53-4fd5-94c1-665c64674219) -> `ExtortSpec`
//! 32. `life` (01c8a554-45a6-46ca-b40a-af0fd4529e40) -> `LifeSpec`
//! 33. `activation.catalog.pinned.v1` (01c8d29f-4924-4d55-80bc-0c0c06bcb733) -> `ActivationCatalogPinnedV15Spec`
//! 34. `resolve_stack_counter_followup` (01da67a5-e3dc-44f4-8a93-513bfa4d8fbc) -> `ResolveStackCounterFollowupSpec`
//! 35. `draw_each_player` (01dc86f3-5ebb-4b10-bf68-8fc9f232c724) -> `DrawEachPlayerSpec`
//! 36. `continuous.characteristics.fixed-public-state.v1` (01e311d2-8fe6-4e64-9575-3ef266985f0b) -> `ContinuousCharacteristicsFixedPublicStateV1Spec`
//! 37. `create_token` (01f06642-015f-40b4-a940-af576ad9e82c) -> `CreateToken2Spec`
//! 38. `create_damage_prevention_shield` (01f29158-2dc9-4b9d-b726-add5d3fd5782) -> `CreateDamagePreventionShieldSpec`
//! 39. `apply_if_public_condition` (01f675c3-d1c4-45c8-8a2e-75f535db3025) -> `ApplyIfPublicConditionSpec`
//! 40. `fixed-triggered-mana-v1` (01f9cfd9-47da-4dbe-a21e-53eccad3864a) -> `FixedTriggeredManaV1Spec`
//! 41. `counter_unless_pay` (020503f5-0915-4cd5-a617-1c7bde045e10) -> `CounterUnlessPaySpec`
//! 42. `grant_target_graveyard_flashback` (02070488-9203-4304-9392-a111d20218c5) -> `GrantTargetGraveyardFlashbackSpec`
//! 43. `counter_opponent_abilities` (02095128-82cd-4531-b47e-471307746f81) -> `CounterOpponentAbilitiesSpec`
//! 44. `creature_power_damage` (0209dc74-ac49-4deb-907a-e9fa49d27a0f) -> `CreaturePowerDamage2Spec`
//! 45. `replacement.zone.dynamic-self-entry-counter.v1` (020d0c91-da68-40da-8561-5522377f3d07) -> `ReplacementZoneDynamicSelfEntryCounterV1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_07;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "choose_objects" => super::w8_bulk_2_9_07::parse_choose_objects_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_07::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_07::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_2_9_07::parse_offer_optional_mana_payment_spec(ctx.schema_version, node)
//!      - "reanimate" => super::w8_bulk_2_9_07::parse_reanimate_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_2_9_07::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_07::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_07::parse_create_token_spec(ctx.schema_version, node)
//!      - "creature_power_damage" => super::w8_bulk_2_9_07::parse_creature_power_damage_spec(ctx.schema_version, node)
//!      - "replacement.token.quantity.v1" => super::w8_bulk_2_9_07::parse_replacement_token_quantity_v1_spec(ctx.schema_version, node)
//!      - "fixed-typed-effect-controller-spell-cast-trigger-v1" => super::w8_bulk_2_9_07::parse_fixed_typed_effect_controller_spell_cast_trigger_v1_spec(ctx.schema_version, node)
//!      - "continuous.attached.fixed-characteristics.v1" => super::w8_bulk_2_9_07::parse_continuous_attached_fixed_characteristics_v1_spec(ctx.schema_version, node)
//!      - "replacement.explore.twice.v1" => super::w8_bulk_2_9_07::parse_replacement_explore_twice_v1_spec(ctx.schema_version, node)
//!      - "permission.cast.own-turn-creature-three-other-exile.v1" => super::w8_bulk_2_9_07::parse_permission_cast_own_turn_creature_three_other_exile_v1_spec(ctx.schema_version, node)
//!      - "delayed_trigger" => super::w8_bulk_2_9_07::parse_delayed_trigger_spec(ctx.schema_version, node)
//!      - "action.draw.miracle-reveal.v1" => super::w8_bulk_2_9_07::parse_action_draw_miracle_reveal_v1_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_07::parse_place_counters_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_07::parse_activation_catalog_pinned_v1_2_spec(ctx.schema_version, node)
//!      - "fixed_hand_inspection" => super::w8_bulk_2_9_07::parse_fixed_hand_inspection_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_07::parse_place_counters_2_spec(ctx.schema_version, node)
//!      - "cabal_therapy_named_nonland_hand_discard" => super::w8_bulk_2_9_07::parse_cabal_therapy_named_nonland_hand_discard_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_2_9_07::parse_offer_optional_effect_2_spec(ctx.schema_version, node)
//!      - "ability.activated.unearth.v1" => super::w8_bulk_2_9_07::parse_ability_activated_unearth_v1_spec(ctx.schema_version, node)
//!      - "ability.trigger.renown.v1" => super::w8_bulk_2_9_07::parse_ability_trigger_renown_v1_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_2_9_07::parse_ability_static_declaration_restriction_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_07::parse_activation_catalog_pinned_v1_3_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_07::parse_activation_catalog_pinned_v1_4_spec(ctx.schema_version, node)
//!      - "first_spell_reveal_top" => super::w8_bulk_2_9_07::parse_first_spell_reveal_top_spec(ctx.schema_version, node)
//!      - "continuous.anthem.subtype-goad.v1" => super::w8_bulk_2_9_07::parse_continuous_anthem_subtype_goad_v1_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_2_9_07::parse_offer_optional_effect_3_spec(ctx.schema_version, node)
//!      - "extort" => super::w8_bulk_2_9_07::parse_extort_spec(ctx.schema_version, node)
//!      - "life" => super::w8_bulk_2_9_07::parse_life_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_07::parse_activation_catalog_pinned_v1_5_spec(ctx.schema_version, node)
//!      - "resolve_stack_counter_followup" => super::w8_bulk_2_9_07::parse_resolve_stack_counter_followup_spec(ctx.schema_version, node)
//!      - "draw_each_player" => super::w8_bulk_2_9_07::parse_draw_each_player_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-public-state.v1" => super::w8_bulk_2_9_07::parse_continuous_characteristics_fixed_public_state_v1_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_07::parse_create_token_2_spec(ctx.schema_version, node)
//!      - "create_damage_prevention_shield" => super::w8_bulk_2_9_07::parse_create_damage_prevention_shield_spec(ctx.schema_version, node)
//!      - "apply_if_public_condition" => super::w8_bulk_2_9_07::parse_apply_if_public_condition_spec(ctx.schema_version, node)
//!      - "fixed-triggered-mana-v1" => super::w8_bulk_2_9_07::parse_fixed_triggered_mana_v1_spec(ctx.schema_version, node)
//!      - "counter_unless_pay" => super::w8_bulk_2_9_07::parse_counter_unless_pay_spec(ctx.schema_version, node)
//!      - "grant_target_graveyard_flashback" => super::w8_bulk_2_9_07::parse_grant_target_graveyard_flashback_spec(ctx.schema_version, node)
//!      - "counter_opponent_abilities" => super::w8_bulk_2_9_07::parse_counter_opponent_abilities_spec(ctx.schema_version, node)
//!      - "creature_power_damage" => super::w8_bulk_2_9_07::parse_creature_power_damage_2_spec(ctx.schema_version, node)
//!      - "replacement.zone.dynamic-self-entry-counter.v1" => super::w8_bulk_2_9_07::parse_replacement_zone_dynamic_self_entry_counter_v1_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_07_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_07_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_07_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut exp: Vec<&str> = expected.to_vec();
        exp.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} keys mismatch: expected {exp:?}, got {got:?}"
        )));
    }
    Ok(map)
}

fn parse_strict_typed<T: for<'de> Deserialize<'de>>(
    schema_version: u16,
    value: &Value,
    expected_keys: &[&str],
    expected_tag: (&str, &str),
    label: &str,
) -> LoweringResult<T> {
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, expected_keys, label)?;
    let tag_val = map
        .get(expected_tag.0)
        .and_then(Value::as_str)
        .unwrap_or_default();
    if tag_val != expected_tag.1 {
        return Err(LoweringError::native(format!(
            "{label} expected {}={:?}, got {tag_val:?}",
            expected_tag.0, expected_tag.1
        )));
    }
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} invalid payload: {err}")))
}

// Exact-key tables
const CHOOSE_OBJECTS_KEYS: &[&str] = &["op", "token_entry_resolution_ordinal"];
const ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const OFFER_OPTIONAL_MANA_PAYMENT_KEYS: &[&str] = &["cost", "effects", "op", "player"];
const REANIMATE_KEYS: &[&str] = &["card", "controller", "followup", "op", "schema_version", "tapped"];
const OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["effects", "op", "player"];
const APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const CREATURE_POWER_DAMAGE_KEYS: &[&str] = &["kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const REPLACEMENT_TOKEN_QUANTITY_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "multiplier", "schema_version"];
const FIXED_TYPED_EFFECT_CONTROLLER_SPELL_CAST_TRIGGER_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "op", "template_id"];
const CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const REPLACEMENT_EXPLORE_TWICE_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const PERMISSION_CAST_OWN_TURN_CREATURE_THREE_OTHER_EXILE_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const DELAYED_TRIGGER_KEYS: &[&str] = &["controller", "op", "received_damage_watch"];
const ACTION_DRAW_MIRACLE_REVEAL_V1_KEYS: &[&str] = &["cost", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const ACTIVATION_CATALOG_PINNED_V1_2_KEYS: &[&str] = &["ability", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const FIXED_HAND_INSPECTION_KEYS: &[&str] = &["action", "inspection", "op", "player", "predicate", "target"];
const PLACE_COUNTERS_2_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const CABAL_THERAPY_NAMED_NONLAND_HAND_DISCARD_KEYS: &[&str] = &["op", "player", "version"];
const OFFER_OPTIONAL_EFFECT_2_KEYS: &[&str] = &["effects", "op", "player"];
const ABILITY_ACTIVATED_UNEARTH_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const ABILITY_TRIGGER_RENOWN_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_3_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_4_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const FIRST_SPELL_REVEAL_TOP_KEYS: &[&str] = &["op", "player", "schema_version"];
const CONTINUOUS_ANTHEM_SUBTYPE_GOAD_V1_KEYS: &[&str] = &["event", "handler_id", "power", "schema_version", "subtype", "toughness"];
const OFFER_OPTIONAL_EFFECT_3_KEYS: &[&str] = &["effects", "op", "player"];
const EXTORT_KEYS: &[&str] = &["op", "player", "schema_version", "source", "stage"];
const LIFE_KEYS: &[&str] = &["delta", "op", "player"];
const ACTIVATION_CATALOG_PINNED_V1_5_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS: &[&str] = &["followups", "op", "schema_version", "stack"];
const DRAW_EACH_PLAYER_KEYS: &[&str] = &["count", "op", "scope"];
const CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const CREATE_TOKEN_2_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const CREATE_DAMAGE_PREVENTION_SHIELD_KEYS: &[&str] = &["aftermath", "application_group_id", "damage_kind", "duration", "mode", "op", "scope", "source", "subject"];
const APPLY_IF_PUBLIC_CONDITION_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const FIXED_TRIGGERED_MANA_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "op", "template_id"];
const COUNTER_UNLESS_PAY_KEYS: &[&str] = &["cost", "op", "player", "schema_version", "stack"];
const GRANT_TARGET_GRAVEYARD_FLASHBACK_KEYS: &[&str] = &["card", "op", "schema_version"];
const COUNTER_OPPONENT_ABILITIES_KEYS: &[&str] = &["op", "player", "schema_version"];
const CREATURE_POWER_DAMAGE_2_KEYS: &[&str] = &["kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "rule_id", "schema_version"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 families)
// ---------------------------------------------------------------------------

//  1. `choose_objects` (011da9c5-aa8a-4fa0-b1f2-62b9f3760476, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub op: String,
    pub token_entry_resolution_ordinal: i64,
}

pub fn parse_choose_objects_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseObjectsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_OBJECTS_KEYS,
        ("op", "choose_objects"),
        "choose_objects",
    )
}

//  2. `activation.catalog.pinned.v1` (011ff7a5-6bce-4784-a19b-e74f7b49b8f1, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

//  3. `ability.activated.mana.fixed-output.v1` (0123b162-0413-4022-acc0-e5bd061d3fb4, `ability:granted:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1",
    )
}

//  4. `offer_optional_mana_payment` (0124977f-06e6-430a-a874-f7d05883a97c, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub cost: Value,
    pub effects: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_MANA_PAYMENT_KEYS,
        ("op", "offer_optional_mana_payment"),
        "offer_optional_mana_payment",
    )
}

//  5. `reanimate` (0129ffe2-389f-4e05-8a04-96461bac39a5, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub followup: Value,
    pub op: String,
    pub schema_version: i64,
    pub tapped: bool,
}

pub fn parse_reanimate_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReanimateSpec> {
    parse_strict_typed(
        schema_version,
        value,
        REANIMATE_KEYS,
        ("op", "reanimate"),
        "reanimate",
    )
}

//  6. `offer_optional_effect` (0131d2ac-d677-45fd-9729-a5428139cb5b, `trigger:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_EFFECT_KEYS,
        ("op", "offer_optional_effect"),
        "offer_optional_effect",
    )
}

//  7. `apply_source_characteristics_until_end_of_turn` (013a465b-7034-45fe-bf62-c3d273131ec5, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub characteristics: Value,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS,
        ("op", "apply_source_characteristics_until_end_of_turn"),
        "apply_source_characteristics_until_end_of_turn",
    )
}

//  8. `create_token` (01432542-2ea7-45bc-bc90-151516faee0e, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

pub fn parse_create_token_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateTokenSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_KEYS,
        ("op", "create_token"),
        "create_token",
    )
}

//  9. `creature_power_damage` (01499544-6850-49f0-a66e-113df19c4340, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: String,
    pub target: String,
    pub target_must_be_creature: bool,
}

pub fn parse_creature_power_damage_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreaturePowerDamageSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATURE_POWER_DAMAGE_KEYS,
        ("op", "creature_power_damage"),
        "creature_power_damage",
    )
}

// 10. `replacement.token.quantity.v1` (01546b7d-a233-4176-8843-d732074dc5b6, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementTokenQuantityV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub multiplier: i64,
    pub schema_version: i64,
}

pub fn parse_replacement_token_quantity_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementTokenQuantityV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_TOKEN_QUANTITY_V1_KEYS,
        ("handler_id", "replacement.token.quantity.v1"),
        "replacement.token.quantity.v1",
    )
}

// 11. `fixed-typed-effect-controller-spell-cast-trigger-v1` (0156c94b-e64c-49de-a46c-a203c5e05e98, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectControllerSpellCastTriggerV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub op: String,
    pub template_id: String,
}

pub fn parse_fixed_typed_effect_controller_spell_cast_trigger_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FixedTypedEffectControllerSpellCastTriggerV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_TYPED_EFFECT_CONTROLLER_SPELL_CAST_TRIGGER_V1_KEYS,
        ("op", "fixed-typed-effect-controller-spell-cast-trigger-v1"),
        "fixed-typed-effect-controller-spell-cast-trigger-v1",
    )
}

// 12. `continuous.attached.fixed-characteristics.v1` (016a6ec3-f4f6-4b47-9931-e0b14a25bd5e, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_attached_fixed_characteristics_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_KEYS,
        ("handler_id", "continuous.attached.fixed-characteristics.v1"),
        "continuous.attached.fixed-characteristics.v1",
    )
}

// 13. `replacement.explore.twice.v1` (0171861e-98d5-4e58-834f-899d8ad7acea, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementExploreTwiceV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modification: Value,
    pub schema_version: i64,
}

pub fn parse_replacement_explore_twice_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementExploreTwiceV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_EXPLORE_TWICE_V1_KEYS,
        ("handler_id", "replacement.explore.twice.v1"),
        "replacement.explore.twice.v1",
    )
}

// 14. `permission.cast.own-turn-creature-three-other-exile.v1` (0177b410-b559-491f-b393-ac3ed774653c, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastOwnTurnCreatureThreeOtherExileV1Spec {
    pub event: String,
    pub grant: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_permission_cast_own_turn_creature_three_other_exile_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermissionCastOwnTurnCreatureThreeOtherExileV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PERMISSION_CAST_OWN_TURN_CREATURE_THREE_OTHER_EXILE_V1_KEYS,
        ("handler_id", "permission.cast.own-turn-creature-three-other-exile.v1"),
        "permission.cast.own-turn-creature-three-other-exile.v1",
    )
}

// 15. `delayed_trigger` (01790829-cc03-430f-a899-2f274b7dbf62, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerSpec {
    pub controller: String,
    pub op: String,
    pub received_damage_watch: Value,
}

pub fn parse_delayed_trigger_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DelayedTriggerSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DELAYED_TRIGGER_KEYS,
        ("op", "delayed_trigger"),
        "delayed_trigger",
    )
}

// 16. `action.draw.miracle-reveal.v1` (017aa9b3-a8ea-4588-9c50-e914a7d8e4ee, `static:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActionDrawMiracleRevealV1Spec {
    pub cost: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_action_draw_miracle_reveal_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActionDrawMiracleRevealV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTION_DRAW_MIRACLE_REVEAL_V1_KEYS,
        ("handler_id", "action.draw.miracle-reveal.v1"),
        "action.draw.miracle-reveal.v1",
    )
}

// 17. `place_counters` (017cadd8-55ee-497a-84d4-6535173bc1eb, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_KEYS,
        ("op", "place_counters"),
        "place_counters",
    )
}

// 18. `activation.catalog.pinned.v1` (01805d0d-3a72-4d26-9475-3e68c278b7fe, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV12Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV12Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_2_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 19. `fixed_hand_inspection` (0180bed7-892a-4af9-ac4b-96c9cd4beb42, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandInspectionSpec {
    pub action: String,
    pub inspection: String,
    pub op: String,
    pub player: String,
    pub predicate: Value,
    pub target: String,
}

pub fn parse_fixed_hand_inspection_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FixedHandInspectionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_HAND_INSPECTION_KEYS,
        ("op", "fixed_hand_inspection"),
        "fixed_hand_inspection",
    )
}

// 20. `place_counters` (0180c67b-c5c8-4a67-9562-d51f9e7ffff5, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters2Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCounters2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_2_KEYS,
        ("op", "place_counters"),
        "place_counters",
    )
}

// 21. `cabal_therapy_named_nonland_hand_discard` (018107d1-ebf7-4657-bc91-c8374af55cc5, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CabalTherapyNamedNonlandHandDiscardSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_cabal_therapy_named_nonland_hand_discard_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CabalTherapyNamedNonlandHandDiscardSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CABAL_THERAPY_NAMED_NONLAND_HAND_DISCARD_KEYS,
        ("op", "cabal_therapy_named_nonland_hand_discard"),
        "cabal_therapy_named_nonland_hand_discard",
    )
}

// 22. `offer_optional_effect` (018327d1-a3ba-4912-9c88-f0f0c54a1750, `trigger:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect2Spec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_effect_2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalEffect2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_EFFECT_2_KEYS,
        ("op", "offer_optional_effect"),
        "offer_optional_effect",
    )
}

// 23. `ability.activated.unearth.v1` (0192ba05-6144-4fec-a803-462ecdf64195, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedUnearthV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_ability_activated_unearth_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedUnearthV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_UNEARTH_V1_KEYS,
        ("handler_id", "ability.activated.unearth.v1"),
        "ability.activated.unearth.v1",
    )
}

// 24. `ability.trigger.renown.v1` (019461d9-63ae-43d3-a9d4-bd745d0cf46c, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerRenownV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_trigger_renown_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityTriggerRenownV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_TRIGGER_RENOWN_V1_KEYS,
        ("handler_id", "ability.trigger.renown.v1"),
        "ability.trigger.renown.v1",
    )
}

// 25. `ability.static.declaration-restriction.v1` (01990628-12b4-49c9-af3d-03120891efc4, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_declaration_restriction_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS,
        ("handler_id", "ability.static.declaration-restriction.v1"),
        "ability.static.declaration-restriction.v1",
    )
}

// 26. `activation.catalog.pinned.v1` (019aa6a6-7be8-4c3d-8f3e-4ccce2b9c3d3, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV13Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_3_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV13Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_3_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 27. `activation.catalog.pinned.v1` (019d0013-52fd-4261-9cc8-7efcee5a4616, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV14Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_4_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV14Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_4_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 28. `first_spell_reveal_top` (01a79429-7d57-4a51-9815-a20905ed4707, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FirstSpellRevealTopSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_first_spell_reveal_top_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FirstSpellRevealTopSpec> {
    parse_strict_typed(
        schema_version,
        value,
        FIRST_SPELL_REVEAL_TOP_KEYS,
        ("op", "first_spell_reveal_top"),
        "first_spell_reveal_top",
    )
}

// 29. `continuous.anthem.subtype-goad.v1` (01b7ced9-5dcb-45ce-bcda-ffdc1afefb2a, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemSubtypeGoadV1Spec {
    pub event: String,
    pub handler_id: String,
    pub power: i64,
    pub schema_version: i64,
    pub subtype: String,
    pub toughness: i64,
}

pub fn parse_continuous_anthem_subtype_goad_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAnthemSubtypeGoadV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ANTHEM_SUBTYPE_GOAD_V1_KEYS,
        ("handler_id", "continuous.anthem.subtype-goad.v1"),
        "continuous.anthem.subtype-goad.v1",
    )
}

// 30. `offer_optional_effect` (01bba3b8-6372-437e-ab34-ae2c8105cd28, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect3Spec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_effect_3_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalEffect3Spec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_EFFECT_3_KEYS,
        ("op", "offer_optional_effect"),
        "offer_optional_effect",
    )
}

// 31. `extort` (01becf76-aa53-4fd5-94c1-665c64674219, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExtortSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
    pub stage: String,
}

pub fn parse_extort_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExtortSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXTORT_KEYS,
        ("op", "extort"),
        "extort",
    )
}

// 32. `life` (01c8a554-45a6-46ca-b40a-af0fd4529e40, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

pub fn parse_life_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LifeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        LIFE_KEYS,
        ("op", "life"),
        "life",
    )
}

// 33. `activation.catalog.pinned.v1` (01c8d29f-4924-4d55-80bc-0c0c06bcb733, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV15Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_5_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV15Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_5_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 34. `resolve_stack_counter_followup` (01da67a5-e3dc-44f4-8a93-513bfa4d8fbc, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterFollowupSpec {
    pub followups: Value,
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

pub fn parse_resolve_stack_counter_followup_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ResolveStackCounterFollowupSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS,
        ("op", "resolve_stack_counter_followup"),
        "resolve_stack_counter_followup",
    )
}

// 35. `draw_each_player` (01dc86f3-5ebb-4b10-bf68-8fc9f232c724, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawEachPlayerSpec {
    pub count: i64,
    pub op: String,
    pub scope: String,
}

pub fn parse_draw_each_player_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DrawEachPlayerSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DRAW_EACH_PLAYER_KEYS,
        ("op", "draw_each_player"),
        "draw_each_player",
    )
}

// 36. `continuous.characteristics.fixed-public-state.v1` (01e311d2-8fe6-4e64-9575-3ef266985f0b, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub source_condition: Value,
    pub target: Value,
}

pub fn parse_continuous_characteristics_fixed_public_state_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_KEYS,
        ("handler_id", "continuous.characteristics.fixed-public-state.v1"),
        "continuous.characteristics.fixed-public-state.v1",
    )
}

// 37. `create_token` (01f06642-015f-40b4-a940-af576ad9e82c, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken2Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: Value,
}

pub fn parse_create_token_2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateToken2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_2_KEYS,
        ("op", "create_token"),
        "create_token",
    )
}

// 38. `create_damage_prevention_shield` (01f29158-2dc9-4b9d-b726-add5d3fd5782, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDamagePreventionShieldSpec {
    pub aftermath: Value,
    pub application_group_id: String,
    pub damage_kind: String,
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub scope: Value,
    pub source: String,
    pub subject: String,
}

pub fn parse_create_damage_prevention_shield_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateDamagePreventionShieldSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_DAMAGE_PREVENTION_SHIELD_KEYS,
        ("op", "create_damage_prevention_shield"),
        "create_damage_prevention_shield",
    )
}

// 39. `apply_if_public_condition` (01f675c3-d1c4-45c8-8a2e-75f535db3025, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub cast_fact: String,
    pub condition: Value,
    pub effects: Value,
    pub mechanic_ids: Value,
    pub op: String,
    pub otherwise_effects: Value,
    pub otherwise_mechanic_ids: Value,
    pub player: String,
    pub prefix_mechanic_ids: Value,
    pub schema_version: i64,
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_IF_PUBLIC_CONDITION_KEYS,
        ("op", "apply_if_public_condition"),
        "apply_if_public_condition",
    )
}

// 40. `fixed-triggered-mana-v1` (01f9cfd9-47da-4dbe-a21e-53eccad3864a, `trigger:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTriggeredManaV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub op: String,
    pub template_id: String,
}

pub fn parse_fixed_triggered_mana_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FixedTriggeredManaV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_TRIGGERED_MANA_V1_KEYS,
        ("op", "fixed-triggered-mana-v1"),
        "fixed-triggered-mana-v1",
    )
}

// 41. `counter_unless_pay` (020503f5-0915-4cd5-a617-1c7bde045e10, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpec {
    pub cost: Value,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub stack: String,
}

pub fn parse_counter_unless_pay_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CounterUnlessPaySpec> {
    parse_strict_typed(
        schema_version,
        value,
        COUNTER_UNLESS_PAY_KEYS,
        ("op", "counter_unless_pay"),
        "counter_unless_pay",
    )
}

// 42. `grant_target_graveyard_flashback` (02070488-9203-4304-9392-a111d20218c5, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTargetGraveyardFlashbackSpec {
    pub card: String,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_grant_target_graveyard_flashback_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantTargetGraveyardFlashbackSpec> {
    parse_strict_typed(
        schema_version,
        value,
        GRANT_TARGET_GRAVEYARD_FLASHBACK_KEYS,
        ("op", "grant_target_graveyard_flashback"),
        "grant_target_graveyard_flashback",
    )
}

// 43. `counter_opponent_abilities` (02095128-82cd-4531-b47e-471307746f81, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterOpponentAbilitiesSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_counter_opponent_abilities_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CounterOpponentAbilitiesSpec> {
    parse_strict_typed(
        schema_version,
        value,
        COUNTER_OPPONENT_ABILITIES_KEYS,
        ("op", "counter_opponent_abilities"),
        "counter_opponent_abilities",
    )
}

// 44. `creature_power_damage` (0209dc74-ac49-4deb-907a-e9fa49d27a0f, `trigger:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamage2Spec {
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: String,
    pub target: String,
    pub target_must_be_creature: bool,
}

pub fn parse_creature_power_damage_2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreaturePowerDamage2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATURE_POWER_DAMAGE_2_KEYS,
        ("op", "creature_power_damage"),
        "creature_power_damage",
    )
}

// 45. `replacement.zone.dynamic-self-entry-counter.v1` (020d0c91-da68-40da-8561-5522377f3d07, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneDynamicSelfEntryCounterV1Spec {
    pub amount_spec: Value,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_dynamic_self_entry_counter_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneDynamicSelfEntryCounterV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS,
        ("handler_id", "replacement.zone.dynamic-self-entry-counter.v1"),
        "replacement.zone.dynamic-self-entry-counter.v1",
    )
}

// ---------------------------------------------------------------------------
// Tagged Union & Dispatch Helper
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2907Spec {
    ChooseObjects(ChooseObjectsSpec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    Reanimate(ReanimateSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    CreateToken(CreateTokenSpec),
    CreaturePowerDamage(CreaturePowerDamageSpec),
    ReplacementTokenQuantityV1(ReplacementTokenQuantityV1Spec),
    FixedTypedEffectControllerSpellCastTriggerV1(FixedTypedEffectControllerSpellCastTriggerV1Spec),
    ContinuousAttachedFixedCharacteristicsV1(ContinuousAttachedFixedCharacteristicsV1Spec),
    ReplacementExploreTwiceV1(ReplacementExploreTwiceV1Spec),
    PermissionCastOwnTurnCreatureThreeOtherExileV1(PermissionCastOwnTurnCreatureThreeOtherExileV1Spec),
    DelayedTrigger(DelayedTriggerSpec),
    ActionDrawMiracleRevealV1(ActionDrawMiracleRevealV1Spec),
    PlaceCounters(PlaceCountersSpec),
    ActivationCatalogPinnedV12(ActivationCatalogPinnedV12Spec),
    FixedHandInspection(FixedHandInspectionSpec),
    PlaceCounters2(PlaceCounters2Spec),
    CabalTherapyNamedNonlandHandDiscard(CabalTherapyNamedNonlandHandDiscardSpec),
    OfferOptionalEffect2(OfferOptionalEffect2Spec),
    AbilityActivatedUnearthV1(AbilityActivatedUnearthV1Spec),
    AbilityTriggerRenownV1(AbilityTriggerRenownV1Spec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    ActivationCatalogPinnedV13(ActivationCatalogPinnedV13Spec),
    ActivationCatalogPinnedV14(ActivationCatalogPinnedV14Spec),
    FirstSpellRevealTop(FirstSpellRevealTopSpec),
    ContinuousAnthemSubtypeGoadV1(ContinuousAnthemSubtypeGoadV1Spec),
    OfferOptionalEffect3(OfferOptionalEffect3Spec),
    Extort(ExtortSpec),
    Life(LifeSpec),
    ActivationCatalogPinnedV15(ActivationCatalogPinnedV15Spec),
    ResolveStackCounterFollowup(ResolveStackCounterFollowupSpec),
    DrawEachPlayer(DrawEachPlayerSpec),
    ContinuousCharacteristicsFixedPublicStateV1(ContinuousCharacteristicsFixedPublicStateV1Spec),
    CreateToken2(CreateToken2Spec),
    CreateDamagePreventionShield(CreateDamagePreventionShieldSpec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    FixedTriggeredManaV1(FixedTriggeredManaV1Spec),
    CounterUnlessPay(CounterUnlessPaySpec),
    GrantTargetGraveyardFlashback(GrantTargetGraveyardFlashbackSpec),
    CounterOpponentAbilities(CounterOpponentAbilitiesSpec),
    CreaturePowerDamage2(CreaturePowerDamage2Spec),
    ReplacementZoneDynamicSelfEntryCounterV1(ReplacementZoneDynamicSelfEntryCounterV1Spec),
}

pub fn dispatch_w8_bulk_2_9_07(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2907Spec>> {
    require_schema_v6(schema_version, key)?;
    let parsed = match key {
        "choose_objects" => W8Bulk2907Spec::ChooseObjects(parse_choose_objects_spec(schema_version, value)?),
        "activation.catalog.pinned.v1" => W8Bulk2907Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1" => W8Bulk2907Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?),
        "offer_optional_mana_payment" => W8Bulk2907Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?),
        "reanimate" => W8Bulk2907Spec::Reanimate(parse_reanimate_spec(schema_version, value)?),
        "offer_optional_effect" => W8Bulk2907Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn" => W8Bulk2907Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?),
        "create_token" => W8Bulk2907Spec::CreateToken(parse_create_token_spec(schema_version, value)?),
        "creature_power_damage" => W8Bulk2907Spec::CreaturePowerDamage(parse_creature_power_damage_spec(schema_version, value)?),
        "replacement.token.quantity.v1" => W8Bulk2907Spec::ReplacementTokenQuantityV1(parse_replacement_token_quantity_v1_spec(schema_version, value)?),
        "fixed-typed-effect-controller-spell-cast-trigger-v1" => W8Bulk2907Spec::FixedTypedEffectControllerSpellCastTriggerV1(parse_fixed_typed_effect_controller_spell_cast_trigger_v1_spec(schema_version, value)?),
        "continuous.attached.fixed-characteristics.v1" => W8Bulk2907Spec::ContinuousAttachedFixedCharacteristicsV1(parse_continuous_attached_fixed_characteristics_v1_spec(schema_version, value)?),
        "replacement.explore.twice.v1" => W8Bulk2907Spec::ReplacementExploreTwiceV1(parse_replacement_explore_twice_v1_spec(schema_version, value)?),
        "permission.cast.own-turn-creature-three-other-exile.v1" => W8Bulk2907Spec::PermissionCastOwnTurnCreatureThreeOtherExileV1(parse_permission_cast_own_turn_creature_three_other_exile_v1_spec(schema_version, value)?),
        "delayed_trigger" => W8Bulk2907Spec::DelayedTrigger(parse_delayed_trigger_spec(schema_version, value)?),
        "action.draw.miracle-reveal.v1" => W8Bulk2907Spec::ActionDrawMiracleRevealV1(parse_action_draw_miracle_reveal_v1_spec(schema_version, value)?),
        "place_counters" => W8Bulk2907Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?),
        "fixed_hand_inspection" => W8Bulk2907Spec::FixedHandInspection(parse_fixed_hand_inspection_spec(schema_version, value)?),
        "cabal_therapy_named_nonland_hand_discard" => W8Bulk2907Spec::CabalTherapyNamedNonlandHandDiscard(parse_cabal_therapy_named_nonland_hand_discard_spec(schema_version, value)?),
        "ability.activated.unearth.v1" => W8Bulk2907Spec::AbilityActivatedUnearthV1(parse_ability_activated_unearth_v1_spec(schema_version, value)?),
        "ability.trigger.renown.v1" => W8Bulk2907Spec::AbilityTriggerRenownV1(parse_ability_trigger_renown_v1_spec(schema_version, value)?),
        "ability.static.declaration-restriction.v1" => W8Bulk2907Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, value)?),
        "first_spell_reveal_top" => W8Bulk2907Spec::FirstSpellRevealTop(parse_first_spell_reveal_top_spec(schema_version, value)?),
        "continuous.anthem.subtype-goad.v1" => W8Bulk2907Spec::ContinuousAnthemSubtypeGoadV1(parse_continuous_anthem_subtype_goad_v1_spec(schema_version, value)?),
        "extort" => W8Bulk2907Spec::Extort(parse_extort_spec(schema_version, value)?),
        "life" => W8Bulk2907Spec::Life(parse_life_spec(schema_version, value)?),
        "resolve_stack_counter_followup" => W8Bulk2907Spec::ResolveStackCounterFollowup(parse_resolve_stack_counter_followup_spec(schema_version, value)?),
        "draw_each_player" => W8Bulk2907Spec::DrawEachPlayer(parse_draw_each_player_spec(schema_version, value)?),
        "continuous.characteristics.fixed-public-state.v1" => W8Bulk2907Spec::ContinuousCharacteristicsFixedPublicStateV1(parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version, value)?),
        "create_damage_prevention_shield" => W8Bulk2907Spec::CreateDamagePreventionShield(parse_create_damage_prevention_shield_spec(schema_version, value)?),
        "apply_if_public_condition" => W8Bulk2907Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, value)?),
        "fixed-triggered-mana-v1" => W8Bulk2907Spec::FixedTriggeredManaV1(parse_fixed_triggered_mana_v1_spec(schema_version, value)?),
        "counter_unless_pay" => W8Bulk2907Spec::CounterUnlessPay(parse_counter_unless_pay_spec(schema_version, value)?),
        "grant_target_graveyard_flashback" => W8Bulk2907Spec::GrantTargetGraveyardFlashback(parse_grant_target_graveyard_flashback_spec(schema_version, value)?),
        "counter_opponent_abilities" => W8Bulk2907Spec::CounterOpponentAbilities(parse_counter_opponent_abilities_spec(schema_version, value)?),
        "replacement.zone.dynamic-self-entry-counter.v1" => W8Bulk2907Spec::ReplacementZoneDynamicSelfEntryCounterV1(parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version, value)?),
        _ => return Ok(None),
    };
    Ok(Some(parsed))
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 families & fail-closed invariants)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid embedded sample JSON")
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let payload = sample_payload(r##"{"op": "choose_objects", "token_entry_resolution_ordinal": 1}"##);
        assert!(parse_choose_objects_spec(5, &payload).is_err());
        assert!(dispatch_w8_bulk_2_9_07(0, "choose_objects", &payload).is_err());
    }

    #[test]
    fn has_exact_keys_checks_exact_arity_and_membership() {
        let exact: Map<String, Value> = serde_json::from_value(json!({"a": 1, "b": 2})).unwrap();
        assert!(has_exact_keys(&exact, &["a", "b"]));
        assert!(!has_exact_keys(&exact, &["a"]));
        assert!(!has_exact_keys(&exact, &["a", "c"]));
        assert!(!has_exact_keys(&exact, &["a", "b", "c"]));
    }

    #[test]
    fn rejects_unknown_extra_field() {
        let mut payload = sample_payload(r##"{"op": "choose_objects", "token_entry_resolution_ordinal": 1}"##);
        payload.as_object_mut().unwrap().insert("__unexpected__".to_string(), json!(true));
        assert!(parse_choose_objects_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_mismatched_tag_value() {
        let mut payload = sample_payload(r##"{"op": "choose_objects", "token_entry_resolution_ordinal": 1}"##);
        payload.as_object_mut().unwrap().insert("op".to_string(), json!("__wrong_tag__"));
        assert!(parse_choose_objects_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_non_object_and_ignores_unknown_dispatch_key() {
        assert!(parse_choose_objects_spec(6, &json!([1, 2, 3])).is_err());
        assert_eq!(dispatch_w8_bulk_2_9_07(6, "__unknown_key__", &json!({})).unwrap(), None);
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"op": "choose_objects", "token_entry_resolution_ordinal": 1}"##);
        let spec = parse_choose_objects_spec(6, &p).expect("choose_objects");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "choose_objects", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ChooseObjects(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "builtin:gain-life:2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "You gain 2 life.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}, {T}: You gain 2 life.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_spec(6, &p).expect("activation.catalog.pinned.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "activation.catalog.pinned.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ActivationCatalogPinnedV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add one mana of any color.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::AbilityActivatedManaFixedOutputV1(spec));
        let p = sample_payload(r##"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "effects": [{"controller": "$controller", "copy_spec": {"cleanup": "none", "exception": {"add_ability_fragments": [{"kind": "granted_triggered", "value": {"ability_id": "trigger:front:n1:granted:token:1", "event": "step.begin", "label": "At the beginning of the end step, sacrifice this permanent.", "schema_version": 1, "semantic_key": "0124977f-06e6-430a-a874-f7d05883a97c:trigger:front:n1:granted:token:1"}}], "add_card_types": [], "add_keywords": ["Haste"], "add_subtypes": [], "colors": null, "creature_subtypes": null, "power": null, "remove_legendary": false, "schema_version": 1, "toughness": null}, "keyword_duration": "zone_object", "origin": "event_object", "schema_version": 1, "temporary_keywords": []}, "op": "create_token", "quantity": 1}], "op": "offer_optional_mana_payment", "player": "$controller"}"##);
        let spec = parse_offer_optional_mana_payment_spec(6, &p).expect("offer_optional_mana_payment");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "offer_optional_mana_payment", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::OfferOptionalManaPayment(spec));
        let p = sample_payload(r##"{"card": "$target.0", "controller": "$controller", "followup": {"departure": "bounce", "end_step": "controllers_next", "haste_duration": "zone_object", "power_boost": 0}, "op": "reanimate", "schema_version": 4, "tapped": false}"##);
        let spec = parse_reanimate_spec(6, &p).expect("reanimate");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "reanimate", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::Reanimate(spec));
        let p = sample_payload(r##"{"effects": [{"destination": "battlefield", "graveyard_aura_entry": {"logical_object_id": "$context.card_object_identity", "ref": "$context.card"}, "op": "self_zone_move", "origin": "graveyard", "source_form": "card", "tapped": false}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_spec(6, &p).expect("offer_optional_effect");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "offer_optional_effect", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::OfferOptionalEffect(spec));
        let p = sample_payload(r##"{"card": "$target.0", "characteristics": {"base_power": 4, "base_toughness": 4, "card_types": null, "colors": null, "creature_subtypes": null, "keywords": [], "remove_all_abilities": false, "retain_creature_subtypes": false, "retain_types": false, "schema_version": 2}, "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 2}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "apply_source_characteristics_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ApplySourceCharacteristicsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["U"], "keywords": ["Flying"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Tyranid Gargoyle"}, "controller": "$controller", "name": "Tyranid Gargoyle Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_spec(6, &p).expect("create_token");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "create_token", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::CreateToken(spec));
        let p = sample_payload(r##"{"kind": "fight", "op": "creature_power_damage", "source": "$source", "source_lki": "$context.creature_power_damage_source_lki", "target": "$target.0", "target_must_be_creature": true}"##);
        let spec = parse_creature_power_damage_spec(6, &p).expect("creature_power_damage");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "creature_power_damage", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::CreaturePowerDamage(spec));
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"condition": {"effect_generated": true, "event_controller": "source_controller"}, "event": "token.create", "handler_id": "replacement.token.quantity.v1", "multiplier": 2, "schema_version": 1}"##);
        let spec = parse_replacement_token_quantity_v1_spec(6, &p).expect("replacement.token.quantity.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "replacement.token.quantity.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ReplacementTokenQuantityV1(spec));
        let p = sample_payload(r##"{"ability_id": "trigger:front:n2", "active_zone": "battlefield", "event": "spell.cast", "op": "fixed-typed-effect-controller-spell-cast-trigger-v1", "template_id": "fixed-typed-effect-controller-spell-cast-trigger-v1"}"##);
        let spec = parse_fixed_typed_effect_controller_spell_cast_trigger_v1_spec(6, &p).expect("fixed-typed-effect-controller-spell-cast-trigger-v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "fixed-typed-effect-controller-spell-cast-trigger-v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::FixedTypedEffectControllerSpellCastTriggerV1(spec));
        let p = sample_payload(r##"{"condition": {"relation": "source_attached_object", "types_all": ["creature"]}, "event": "characteristics.evaluate", "handler_id": "continuous.attached.fixed-characteristics.v1", "modifier": {"add_abilities": [], "add_ability_fragments": [{"kind": "static_component", "value": {"event": "characteristics.evaluate", "grant_timestamp": null, "schema_version": 3, "semantic_key": "016a6ec3-f4f6-4b47-9931-e0b14a25bd5e:static:granted:front:n2"}}], "add_rules_text": [], "base_power": null, "base_toughness": null, "color_operations": [], "power": 0, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false, "toughness": 1, "type_operations": []}, "schema_version": 1}"##);
        let spec = parse_continuous_attached_fixed_characteristics_v1_spec(6, &p).expect("continuous.attached.fixed-characteristics.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "continuous.attached.fixed-characteristics.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ContinuousAttachedFixedCharacteristicsV1(spec));
        let p = sample_payload(r##"{"condition": {"affected_permanent": "controlled_creature"}, "event": "replace", "handler_id": "replacement.explore.twice.v1", "modification": {"action": "explore_twice"}, "schema_version": 1}"##);
        let spec = parse_replacement_explore_twice_v1_spec(6, &p).expect("replacement.explore.twice.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "replacement.explore.twice.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ReplacementExploreTwiceV1(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "grant": {"origins": ["graveyard"], "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": []}], "schema_version": 8, "source_scope": "three_other_exile_on_own_turn", "without_mana_cost": false}, "handler_id": "permission.cast.own-turn-creature-three-other-exile.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_permission_cast_own_turn_creature_three_other_exile_v1_spec(6, &p).expect("permission.cast.own-turn-creature-three-other-exile.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "permission.cast.own-turn-creature-three-other-exile.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::PermissionCastOwnTurnCreatureThreeOtherExileV1(spec));
        let p = sample_payload(r##"{"controller": "$controller", "op": "delayed_trigger", "received_damage_watch": {"creature": "$target.0", "schema_version": 1}}"##);
        let spec = parse_delayed_trigger_spec(6, &p).expect("delayed_trigger");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "delayed_trigger", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::DelayedTrigger(spec));
        let p = sample_payload(r##"{"cost": {"cost_text": "{1}{B}", "mana_cost": {"B": 1, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "schema_version": 1}, "event": "draw.miracle_reveal", "handler_id": "action.draw.miracle-reveal.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_action_draw_miracle_reveal_v1_spec(6, &p).expect("action.draw.miracle-reveal.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "action.draw.miracle-reveal.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ActionDrawMiracleRevealV1(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_spec(6, &p).expect("place_counters");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "place_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::PlaceCounters(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "announced_x_symbols": 1, "builtin_semantic_key": "01805d0d-3a72-4d26-9475-3e68c278b7fe:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{X}{R}, {T}, Sacrifice this creature", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "It deals X damage to any target.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 1, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{X}{R}, {T}, Sacrifice this creature: It deals X damage to any target.", "sacrifice_source": true, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["player", "permanent"], "count": 1, "predicate": "damageable", "zones": ["player", "battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_2_spec(6, &p).expect("activation.catalog.pinned.v1");
        assert_eq!(spec.handler_id, "activation.catalog.pinned.v1");
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"action": "discard", "inspection": "reveal", "op": "fixed_hand_inspection", "player": "$controller", "predicate": {"excluded_supertypes": [], "mana_value_max": null, "mana_value_min": null, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}}, "target": "$target.0"}"##);
        let spec = parse_fixed_hand_inspection_spec(6, &p).expect("fixed_hand_inspection");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "fixed_hand_inspection", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::FixedHandInspection(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$target.0", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_2_spec(6, &p).expect("place_counters");
        assert_eq!(spec.op, "place_counters");
        let p = sample_payload(r##"{"op": "cabal_therapy_named_nonland_hand_discard", "player": "$controller", "version": 1}"##);
        let spec = parse_cabal_therapy_named_nonland_hand_discard_spec(6, &p).expect("cabal_therapy_named_nonland_hand_discard");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "cabal_therapy_named_nonland_hand_discard", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::CabalTherapyNamedNonlandHandDiscard(spec));
        let p = sample_payload(r##"{"effects": [{"destination": "hand", "op": "self_zone_move", "origin": "graveyard", "source_form": "card", "tapped": false, "triggered_graveyard_hand_version": 1}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_2_spec(6, &p).expect("offer_optional_effect");
        assert_eq!(spec.op, "offer_optional_effect");
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{3}{B}", "line_index": 1, "mana_cost": {"B": 1, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 0, "W": 0}, "oracle_line": "Unearth {3}{B} ({3}{B}: Return this card from your graveyard to the battlefield. It gains haste. Exile it at the beginning of the next end step or if it would leave the battlefield. Unearth only as a sorcery.)", "schema_version": 1}, "event": "activate", "handler_id": "ability.activated.unearth.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_ability_activated_unearth_v1_spec(6, &p).expect("ability.activated.unearth.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "ability.activated.unearth.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::AbilityActivatedUnearthV1(spec));
        let p = sample_payload(r##"{"event": "damage.dealt.self", "fragment": {"kind": "damage_keyword_trigger", "value": {"amount": 2, "kind": "renown", "schema_version": 1}}, "handler_id": "ability.trigger.renown.v1", "schema_version": 1}"##);
        let spec = parse_ability_trigger_renown_v1_spec(6, &p).expect("ability.trigger.renown.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "ability.trigger.renown.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::AbilityTriggerRenownV1(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": null, "count": 0, "declarations": ["block"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": {"operand": "source", "operator": "gt", "stat": "power", "value": null}, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-source-power-block-prohibition-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_spec(6, &p).expect("ability.static.declaration-restriction.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "ability.static.declaration-restriction.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::AbilityStaticDeclarationRestrictionV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "019aa6a6-7be8-4c3d-8f3e-4ccce2b9c3d3:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{W}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Jareth gains protection from the color of your choice until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{W}: Jareth gains protection from the color of your choice until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_3_spec(6, &p).expect("activation.catalog.pinned.v1");
        assert_eq!(spec.handler_id, "activation.catalog.pinned.v1");
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "019d0013-52fd-4261-9cc8-7efcee5a4616:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Switch target creature's power and toughness until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}: Switch target creature's power and toughness until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_4_spec(6, &p).expect("activation.catalog.pinned.v1");
        assert_eq!(spec.handler_id, "activation.catalog.pinned.v1");
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"op": "first_spell_reveal_top", "player": "$controller", "schema_version": 1}"##);
        let spec = parse_first_spell_reveal_top_spec(6, &p).expect("first_spell_reveal_top");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "first_spell_reveal_top", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::FirstSpellRevealTop(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.anthem.subtype-goad.v1", "power": 1, "schema_version": 1, "subtype": "tribble", "toughness": 0}"##);
        let spec = parse_continuous_anthem_subtype_goad_v1_spec(6, &p).expect("continuous.anthem.subtype-goad.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "continuous.anthem.subtype-goad.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ContinuousAnthemSubtypeGoadV1(spec));
        let p = sample_payload(r##"{"effects": [{"card": "$source.zone_object", "op": "untap"}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_3_spec(6, &p).expect("offer_optional_effect");
        assert_eq!(spec.op, "offer_optional_effect");
        let p = sample_payload(r##"{"op": "extort", "player": "$controller", "schema_version": 1, "source": "$source", "stage": "pay"}"##);
        let spec = parse_extort_spec(6, &p).expect("extort");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "extort", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::Extort(spec));
        let p = sample_payload(r##"{"delta": 3, "op": "life", "player": "$controller"}"##);
        let spec = parse_life_spec(6, &p).expect("life");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "life", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::Life(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "01c8d29f-4924-4d55-80bc-0c0c06bcb733:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{W}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target permanent you control gains protection from white until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}{W}: Target permanent you control gains protection from white until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller_relation": "you", "count": 1, "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_5_spec(6, &p).expect("activation.catalog.pinned.v1");
        assert_eq!(spec.handler_id, "activation.catalog.pinned.v1");
        let p = sample_payload(r##"{"followups": [{"amount": 2, "op": "damage", "source": "$source", "target": "$target.current_controller.0"}], "op": "resolve_stack_counter_followup", "schema_version": 1, "stack": "$target.0"}"##);
        let spec = parse_resolve_stack_counter_followup_spec(6, &p).expect("resolve_stack_counter_followup");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "resolve_stack_counter_followup", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ResolveStackCounterFollowup(spec));
        let p = sample_payload(r##"{"count": 1, "op": "draw_each_player", "scope": "controller_opponents"}"##);
        let spec = parse_draw_each_player_spec(6, &p).expect("draw_each_player");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "draw_each_player", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::DrawEachPlayer(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-public-state.v1", "modifier": {"add_abilities": [], "power": -2, "toughness": -2}, "schema_version": 1, "source_condition": {"amount": 1, "counter_name": null, "fact": "permanent_color_is_most_common", "fact_parameter": "G", "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 7}, "target": {"exclude_source": false, "kind": "source", "predicate": null, "target_controller": null, "types_all": []}}"##);
        let spec = parse_continuous_characteristics_fixed_public_state_v1_spec(6, &p).expect("continuous.characteristics.fixed-public-state.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "continuous.characteristics.fixed-public-state.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ContinuousCharacteristicsFixedPublicStateV1(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"characteristics": {"colors": ["R"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Goblin"}, "controller": "$controller", "name": "Goblin Token", "op": "create_token", "quantity": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "literal_name": "Goblin Gathering", "mana_colors": [], "multiplier": 1, "offset": 2, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": [], "zones": ["graveyard"]}, "reduction": "object_count", "schema_version": 7, "scope": "controller_zone"}, "schema_version": 1}}"##);
        let spec = parse_create_token_2_spec(6, &p).expect("create_token");
        assert_eq!(spec.op, "create_token");
        let p = sample_payload(r##"{"aftermath": [{"fixed_amount": 0, "kind": "deal_damage", "per_prevented": 1, "recipient": null, "recipient_kind": "prevented_source_creature_or_controller", "source": "$source"}], "application_group_id": "$stack", "damage_kind": "any", "duration": "until_end_of_turn", "mode": "all", "op": "create_damage_prevention_shield", "scope": {"excluded_source_ref": null, "excluded_target_ref": null, "source_characteristics_all": [], "source_characteristics_any": [], "source_characteristics_none": [], "source_colors_any": [], "source_colors_none": [], "source_controller_relation": "opponent", "source_ref": null, "target_characteristics_all": [], "target_characteristics_any": [], "target_characteristics_none": [], "target_controller_relation": "source_controller", "target_kinds": ["player"], "target_ref": null}, "source": "$source", "subject": "*"}"##);
        let spec = parse_create_damage_prevention_shield_spec(6, &p).expect("create_damage_prevention_shield");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "create_damage_prevention_shield", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::CreateDamagePreventionShield(spec));
        let p = sample_payload(r##"{"cast_fact": "$context.main_phase_cast", "condition": {"kind": "cast_during_own_main_phase", "schema_version": 1}, "effects": [{"count": 2, "op": "draw", "player": "$controller", "private": true}, {"delta": 2, "op": "life", "player": "$controller"}], "mechanic_ids": ["cr-121-drawing-a-card", "cr-119-life"], "op": "apply_if_public_condition", "otherwise_effects": [{"count": 2, "op": "draw", "player": "$controller", "private": true}], "otherwise_mechanic_ids": ["cr-121-drawing-a-card"], "player": "$controller", "prefix_mechanic_ids": [], "schema_version": 27}"##);
        let spec = parse_apply_if_public_condition_spec(6, &p).expect("apply_if_public_condition");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "apply_if_public_condition", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ApplyIfPublicCondition(spec));
        let p = sample_payload(r##"{"ability_id": "trigger:front:n3", "active_zone": "battlefield", "event": "mana.tap.production", "op": "fixed-triggered-mana-v1", "template_id": "fixed-triggered-mana-v1"}"##);
        let spec = parse_fixed_triggered_mana_v1_spec(6, &p).expect("fixed-triggered-mana-v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "fixed-triggered-mana-v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::FixedTriggeredManaV1(spec));
        let p = sample_payload(r##"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "op": "counter_unless_pay", "player": "$target_group.clause_0.current_controller.0", "schema_version": 2, "stack": "$target_group.clause_0.0"}"##);
        let spec = parse_counter_unless_pay_spec(6, &p).expect("counter_unless_pay");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "counter_unless_pay", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::CounterUnlessPay(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "grant_target_graveyard_flashback", "schema_version": 1}"##);
        let spec = parse_grant_target_graveyard_flashback_spec(6, &p).expect("grant_target_graveyard_flashback");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "grant_target_graveyard_flashback", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::GrantTargetGraveyardFlashback(spec));
        let p = sample_payload(r##"{"op": "counter_opponent_abilities", "player": "$controller", "schema_version": 1}"##);
        let spec = parse_counter_opponent_abilities_spec(6, &p).expect("counter_opponent_abilities");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "counter_opponent_abilities", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::CounterOpponentAbilities(spec));
        let p = sample_payload(r##"{"kind": "fight", "op": "creature_power_damage", "source": "$source", "source_lki": "$context.creature_power_damage_source_lki", "target": "$target.0", "target_must_be_creature": true}"##);
        let spec = parse_creature_power_damage_2_spec(6, &p).expect("creature_power_damage");
        assert_eq!(spec.op, "creature_power_damage");
        let p = sample_payload(r##"{"amount_spec": {"calculation": "fixed_if_at_least", "coefficient": 4, "minimum": 1, "offset": 0, "quantity": null, "value_source": "creatures_died"}, "counter_name": "+1/+1", "event": "zone.change", "handler_id": "replacement.zone.dynamic-self-entry-counter.v1", "rule_id": "614.1c", "schema_version": 1}"##);
        let spec = parse_replacement_zone_dynamic_self_entry_counter_v1_spec(6, &p).expect("replacement.zone.dynamic-self-entry-counter.v1");
        let dispatched = dispatch_w8_bulk_2_9_07(6, "replacement.zone.dynamic-self-entry-counter.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2907Spec::ReplacementZoneDynamicSelfEntryCounterV1(spec));
    }

}
