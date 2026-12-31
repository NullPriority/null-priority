//! W8_HOOKLIST:
//! Additive Wave 8V zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 11)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `8` or `9`, sorted
//! ascending by `oracle_id`, slice `[45:90]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8v_10_bulk_2_9_11.json`).
//!
//! Covered families (45 total):
//!  1. `rule.cast.prohibition.fixed-public.v1` (81ba3a33-0e04-4f68-9a42-1dd717733b57) -> `RuleCastProhibitionFixedPublicV1Spec`
//!  2. `move_fixed_counter` (81ba75af-eddc-4344-befb-419ebfb855a3) -> `MoveFixedCounterSpec`
//!  3. `create_damage_prevention_shield` (81bac4b8-277b-415a-9064-a80a68fd7051) -> `CreateDamagePreventionShieldSpec`
//!  4. `ability.activated.mana.public-quantity.v1` (81c515b7-9174-4b34-ad07-4144e3dbaaac) -> `AbilityActivatedManaPublicQuantityV1Spec`
//!  5. `search` (81c70ae7-3c18-4c9b-8505-e4db9e0e6518) -> `SearchSpec`
//!  6. `search` (81d62f0a-b2ba-4e87-9003-e5472bd1101f) -> `Search06Spec`
//!  7. `apply_source_characteristics_until_end_of_turn` (81d6b42e-9c41-4d1e-bd28-4662e1fde572) -> `ApplySourceCharacteristicsUntilEndOfSpec`
//!  8. `search` (81d72511-88b4-45ec-a5a9-e722caf55577) -> `Search08Spec`
//!  9. `ability.static.target-prohibition.v1` (81de0cb1-6665-41eb-8dfc-bb30192e1359) -> `AbilityStaticTargetProhibitionV1Spec`
//! 10. `shuffle_into_library` (81f022a7-fd19-4340-b8a0-6b11ab3e9d91) -> `ShuffleIntoLibrarySpec`
//! 11. `apply_source_characteristics_until_end_of_turn` (81f44bac-d28c-4dc1-922c-f4ebda817276) -> `ApplySourceCharacteristicsUntilEndOf11Spec`
//! 12. `tap` (81f5c70f-fbb1-4b3a-a048-1f4602adfa0e) -> `TapSpec`
//! 13. `resolve_stack_counter_followup` (81fa8e6a-5fb8-43de-802f-df5b985c6a7d) -> `ResolveStackCounterFollowupSpec`
//! 14. `replacement.zone.external-entry-tapped.v1` (81fdd1c4-d43b-4f8b-8712-7c2bf45a3e0b) -> `ReplacementZoneExternalEntryTappedV1Spec`
//! 15. `ability.static.enchant.v1` (81fe554a-5257-446c-ad53-ee45bf5edb40) -> `AbilityStaticEnchantV1Spec`
//! 16. `modify_stats_until_end_of_turn` (82076865-7917-4d3b-8fe8-c21bfcd64d29) -> `ModifyStatsUntilEndOfTurnSpec`
//! 17. `place_counters` (8215f4a2-7131-426b-ad9c-6427caabd715) -> `PlaceCountersSpec`
//! 18. `mill` (82184f0a-54a1-4ae0-9b99-2b3450c6e544) -> `MillSpec`
//! 19. `apply_source_characteristics_until_end_of_turn` (821ce349-5379-4415-89e2-224e21dda24b) -> `ApplySourceCharacteristicsUntilEndOf19Spec`
//! 20. `cast_targeted_graveyard_spell` (821e8648-222c-4b33-a8bd-e8bfff7dcd9e) -> `CastTargetedGraveyardSpellSpec`
//! 21. `casting.kicker.variable-mana.v1` (8222321f-b74d-4f74-9ee7-79455433345a) -> `CastingKickerVariableManaV1Spec`
//! 22. `phase_out_permanent` (82246ef2-4267-4daf-9463-908c2e142e7d) -> `PhaseOutPermanentSpec`
//! 23. `offer_optional_mana_payment` (8229954b-e1ef-4503-8443-2356e2a87663) -> `OfferOptionalManaPaymentSpec`
//! 24. `apply_source_characteristics_until_end_of_turn` (822b6d56-939a-42b9-b50c-9a8ba50ec3ad) -> `ApplySourceCharacteristicsUntilEndOf24Spec`
//! 25. `ability.static.as-unblocked-assignment.v1` (822cecd9-f93e-4fd4-a496-9bec653b4099) -> `AbilityStaticAsUnblockedAssignmentV1Spec`
//! 26. `choose_permanents_to_keep_by_type` (822ef47e-3f1b-40a6-8c5c-fea3d7deba5b) -> `ChoosePermanentsToKeepByTypeSpec`
//! 27. `activation.catalog.pinned.v1` (823006a8-098c-457a-8546-77ae2457c459) -> `ActivationCatalogPinnedV1Spec`
//! 28. `place_counters` (82321fa9-7a95-4c9d-988e-2140eaf1a083) -> `PlaceCounters28Spec`
//! 29. `ability.static.protection.v1` (82344b5b-7cd9-460d-9966-f09432ed8e59) -> `AbilityStaticProtectionV1Spec`
//! 30. `draw` (82406175-63b3-4972-be8b-db0e70c908cb) -> `DrawSpec`
//! 31. `move_public_zone_set` (8241277d-654f-4985-9d49-a22c1e59eec2) -> `MovePublicZoneSetSpec`
//! 32. `activation.catalog.pinned.v1` (8242cd78-6675-43b5-8924-0a88c3aa6f76) -> `ActivationCatalogPinnedV132Spec`
//! 33. `continuous.ability.fixed-query-keyword-grant.v1` (824abca7-b5e2-4ddb-ac7d-b7d04758a3c9) -> `ContinuousAbilityFixedQueryKeywordGrSpec`
//! 34. `activation.catalog.pinned.v1` (8255a797-ddd3-4db0-a3f5-dd8f38c3b908) -> `ActivationCatalogPinnedV134Spec`
//! 35. `regenerate` (8262dbb3-7abb-4de8-9a1d-edee71906a10) -> `RegenerateSpec`
//! 36. `ability.static.declaration-restriction.v1` (8267561e-bc25-4aaa-8242-f6d7ec88143e) -> `AbilityStaticDeclarationRestrictionVSpec`
//! 37. `printed-keyword-list-v1` (826a0db6-195a-4697-9bd6-f544b279e3cf) -> `PrintedKeywordListV1Spec`
//! 38. `ability.activated.mana.fixed-output.v1` (826d4279-1576-4898-a1c2-26fd547fb0d0) -> `AbilityActivatedManaFixedOutputV1Spec`
//! 39. `ability.activated.mana.public-quantity.v1` (826e6a6f-3b66-4225-87ee-04e345e047b3) -> `AbilityActivatedManaPublicQuantityV139Spec`
//! 40. `replacement.zone.riot-entry-choice.v1` (827b3ed0-09b3-4d89-8b81-dd89cc002782) -> `ReplacementZoneRiotEntryChoiceV1Spec`
//! 41. `ability.activated.mana.fixed-result.v2` (82800275-1edf-4aa0-af9e-59dea82d7c6a) -> `AbilityActivatedManaFixedResultV2Spec`
//! 42. `ability.activated.mana.fixed-output.v1` (8281f2b9-e81b-48da-812a-8713b2adf8ab) -> `AbilityActivatedManaFixedOutputV142Spec`
//! 43. `choose_linked_graveyard_exile` (8284c6ae-d86e-4f72-81da-7d3f9861fd12) -> `ChooseLinkedGraveyardExileSpec`
//! 44. `move` (829436df-a48b-4535-84ec-64682a16949b) -> `MoveSpec`
//! 45. `ability.static.enchant.v1` (829a4110-9209-45e9-b1a5-25e005711118) -> `AbilityStaticEnchantV145Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_11;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "rule.cast.prohibition.fixed-public.v1" => super::w8_bulk_2_9_11::parse_rule_cast_prohibition_fixed_public_v_spec(ctx.schema_version, node)
//!      - "move_fixed_counter" => super::w8_bulk_2_9_11::parse_move_fixed_counter_spec(ctx.schema_version, node)
//!      - "create_damage_prevention_shield" => super::w8_bulk_2_9_11::parse_create_damage_prevention_shield_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.public-quantity.v1" => super::w8_bulk_2_9_11::parse_ability_activated_mana_public_quanti_spec(ctx.schema_version, node)
//!      - "search" => super::w8_bulk_2_9_11::parse_search_spec(ctx.schema_version, node)
//!      - "search" => super::w8_bulk_2_9_11::parse_search_06_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_11::parse_apply_source_characteristics_until_e_spec(ctx.schema_version, node)
//!      - "search" => super::w8_bulk_2_9_11::parse_search_08_spec(ctx.schema_version, node)
//!      - "ability.static.target-prohibition.v1" => super::w8_bulk_2_9_11::parse_ability_static_target_prohibition_v1_spec(ctx.schema_version, node)
//!      - "shuffle_into_library" => super::w8_bulk_2_9_11::parse_shuffle_into_library_spec(ctx.schema_version, node)
//!      - (... remaining 35 entries in `w8_reports/w8v_10_bulk_2_9_11.json`)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_11_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_11_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_11_SCHEMA_VERSION}, got {schema_version}"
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
    expected_tag: Option<(&str, &str)>,
    label: &str,
) -> LoweringResult<T> {
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, expected_keys, label)?;
    if let Some((tk, tv)) = expected_tag {
        let got = map.get(tk).and_then(Value::as_str).unwrap_or_default();
        if got != tv {
            return Err(LoweringError::native(format!(
                "{label} expected {tk}={tv:?}, got {got:?}"
            )));
        }
    }
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} invalid payload: {err}")))
}

// Exact-key tables
const K01_RULE_CAST_PROHIBITION_FIXED_PUBLIC_KEYS: &[&str] = &["affects_abilities", "chosen_name", "condition", "event", "handler_id", "kind", "maximum_per_turn", "origin_zones", "player_scope", "required_enchant_spec", "schema_version", "spell_queries"];
const K02_MOVE_FIXED_COUNTER_KEYS: &[&str] = &["form", "from_ref", "op", "player", "schema_version", "to_ref"];
const K03_CREATE_DAMAGE_PREVENTION_SHIELD_KEYS: &[&str] = &["chosen_source", "damage_kind", "duration", "mode", "op", "source", "source_predicate", "subject"];
const K04_ABILITY_ACTIVATED_MANA_PUBLIC_QUAN_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K05_SEARCH_KEYS: &[&str] = &["count", "destination", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const K06_SEARCH_KEYS: &[&str] = &["count", "destination", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const K07_APPLY_SOURCE_CHARACTERISTICS_UNTIL_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const K08_SEARCH_KEYS: &[&str] = &["count", "destination", "op", "qualification", "reveal", "schema_version", "selector", "shuffle_after", "zone"];
const K09_ABILITY_STATIC_TARGET_PROHIBITION__KEYS: &[&str] = &["event", "handler_id", "restrictions", "schema_version"];
const K10_SHUFFLE_INTO_LIBRARY_KEYS: &[&str] = &["card", "op"];
const K11_APPLY_SOURCE_CHARACTERISTICS_UNTIL_KEYS: &[&str] = &["cards", "keywords", "maximum_targets", "op", "power", "schema_version", "toughness", "while_source_remains_tapped"];
const K12_TAP_KEYS: &[&str] = &["card", "op"];
const K13_RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS: &[&str] = &["op", "result", "schema_version", "stack"];
const K14_REPLACEMENT_ZONE_EXTERNAL_ENTRY_TA_KEYS: &[&str] = &["event", "handler_id", "schema_version", "source_relation", "types_any"];
const K15_ABILITY_STATIC_ENCHANT_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K16_MODIFY_STATS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K17_PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K18_MILL_KEYS: &[&str] = &["count", "op", "player"];
const K19_APPLY_SOURCE_CHARACTERISTICS_UNTIL_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K20_CAST_TARGETED_GRAVEYARD_SPELL_KEYS: &[&str] = &["any_type_paid_cast_version", "card", "exile_on_graveyard", "op", "owner_relation", "player"];
const K21_CASTING_KICKER_VARIABLE_MANA_V1_KEYS: &[&str] = &["event", "handler_id", "kicker", "requires_complete_card_program", "schema_version"];
const K22_PHASE_OUT_PERMANENT_KEYS: &[&str] = &["op", "schema_version", "subject"];
const K23_OFFER_OPTIONAL_MANA_PAYMENT_KEYS: &[&str] = &["op", "payment", "player", "reflexive_program", "schema_version"];
const K24_APPLY_SOURCE_CHARACTERISTICS_UNTIL_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const K25_ABILITY_STATIC_AS_UNBLOCKED_ASSIGN_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K26_CHOOSE_PERMANENTS_TO_KEEP_BY_TYPE_KEYS: &[&str] = &["mode", "op", "player", "schema_version"];
const K27_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K28_PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K29_ABILITY_STATIC_PROTECTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K30_DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const K31_MOVE_PUBLIC_ZONE_SET_KEYS: &[&str] = &["op", "set", "source"];
const K32_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K33_CONTINUOUS_ABILITY_FIXED_QUERY_KEY_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K34_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K35_REGENERATE_KEYS: &[&str] = &["card", "op"];
const K36_ABILITY_STATIC_DECLARATION_RESTRIC_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K37_PRINTED_KEYWORD_LIST_V1_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K38_ABILITY_ACTIVATED_MANA_FIXED_OUTPU_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K39_ABILITY_ACTIVATED_MANA_PUBLIC_QUAN_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K40_REPLACEMENT_ZONE_RIOT_ENTRY_CHOICE_KEYS: &[&str] = &["alternative_keyword", "amount", "counter_name", "event", "handler_id", "rule_id", "schema_version"];
const K41_ABILITY_ACTIVATED_MANA_FIXED_RESUL_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K42_ABILITY_ACTIVATED_MANA_FIXED_OUTPU_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K43_CHOOSE_LINKED_GRAVEYARD_EXILE_KEYS: &[&str] = &["binding_id", "graveyard_return_key", "linked_graveyard_combat", "op", "schema_version"];
const K44_MOVE_VAL_KEYS: &[&str] = &["card", "destination", "op", "position"];
const K45_ABILITY_STATIC_ENCHANT_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 entries)
// ---------------------------------------------------------------------------

//  1. `rule.cast.prohibition.fixed-public.v1` (81ba3a33-0e04-4f68-9a42-1dd717733b57, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleCastProhibitionFixedPublicV1Spec {
    pub affects_abilities: bool,
    pub chosen_name: bool,
    pub condition: String,
    pub event: String,
    pub handler_id: String,
    pub kind: String,
    pub maximum_per_turn: Option<Value>,
    pub origin_zones: Vec<Value>,
    pub player_scope: String,
    pub required_enchant_spec: Option<Value>,
    pub schema_version: i64,
    pub spell_queries: Vec<Value>,
}

pub fn parse_rule_cast_prohibition_fixed_public_v_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RuleCastProhibitionFixedPublicV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K01_RULE_CAST_PROHIBITION_FIXED_PUBLIC_KEYS,
        Some(("handler_id", "rule.cast.prohibition.fixed-public.v1")),
        "rule.cast.prohibition.fixed-public.v1",
    )
}

//  2. `move_fixed_counter` (81ba75af-eddc-4344-befb-419ebfb855a3, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedCounterSpec {
    pub form: String,
    pub from_ref: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub to_ref: String,
}

pub fn parse_move_fixed_counter_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MoveFixedCounterSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K02_MOVE_FIXED_COUNTER_KEYS,
        Some(("op", "move_fixed_counter")),
        "move_fixed_counter",
    )
}

//  3. `create_damage_prevention_shield` (81bac4b8-277b-415a-9064-a80a68fd7051, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDamagePreventionShieldSpec {
    pub chosen_source: String,
    pub damage_kind: String,
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub source: String,
    pub source_predicate: Value,
    pub subject: String,
}

pub fn parse_create_damage_prevention_shield_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateDamagePreventionShieldSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K03_CREATE_DAMAGE_PREVENTION_SHIELD_KEYS,
        Some(("op", "create_damage_prevention_shield")),
        "create_damage_prevention_shield",
    )
}

//  4. `ability.activated.mana.public-quantity.v1` (81c515b7-9174-4b34-ad07-4144e3dbaaac, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_public_quanti_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaPublicQuantityV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K04_ABILITY_ACTIVATED_MANA_PUBLIC_QUAN_KEYS,
        Some(("handler_id", "ability.activated.mana.public-quantity.v1")),
        "ability.activated.mana.public-quantity.v1",
    )
}

//  5. `search` (81c70ae7-3c18-4c9b-8505-e4db9e0e6518, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub count: Value,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: Value,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

pub fn parse_search_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SearchSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K05_SEARCH_KEYS,
        Some(("op", "search")),
        "search",
    )
}

//  6. `search` (81d62f0a-b2ba-4e87-9003-e5472bd1101f, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Search06Spec {
    pub count: Value,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: Value,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

pub fn parse_search_06_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Search06Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K06_SEARCH_KEYS,
        Some(("op", "search")),
        "search",
    )
}

//  7. `apply_source_characteristics_until_end_of_turn` (81d6b42e-9c41-4d1e-bd28-4662e1fde572, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfSpec {
    pub card: String,
    pub characteristics: Value,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_apply_source_characteristics_until_e_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K07_APPLY_SOURCE_CHARACTERISTICS_UNTIL_KEYS,
        Some(("op", "apply_source_characteristics_until_end_of_turn")),
        "apply_source_characteristics_until_end_of_turn",
    )
}

//  8. `search` (81d72511-88b4-45ec-a5a9-e722caf55577, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Search08Spec {
    pub count: Value,
    pub destination: String,
    pub op: String,
    pub qualification: Value,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: Value,
    pub shuffle_after: bool,
    pub zone: String,
}

pub fn parse_search_08_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Search08Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K08_SEARCH_KEYS,
        Some(("op", "search")),
        "search",
    )
}

//  9. `ability.static.target-prohibition.v1` (81de0cb1-6665-41eb-8dfc-bb30192e1359, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticTargetProhibitionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub restrictions: Vec<Value>,
    pub schema_version: i64,
}

pub fn parse_ability_static_target_prohibition_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticTargetProhibitionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K09_ABILITY_STATIC_TARGET_PROHIBITION__KEYS,
        Some(("handler_id", "ability.static.target-prohibition.v1")),
        "ability.static.target-prohibition.v1",
    )
}

// 10. `shuffle_into_library` (81f022a7-fd19-4340-b8a0-6b11ab3e9d91, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ShuffleIntoLibrarySpec {
    pub card: String,
    pub op: String,
}

pub fn parse_shuffle_into_library_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ShuffleIntoLibrarySpec> {
    parse_strict_typed(
        schema_version,
        value,
        K10_SHUFFLE_INTO_LIBRARY_KEYS,
        Some(("op", "shuffle_into_library")),
        "shuffle_into_library",
    )
}

// 11. `apply_source_characteristics_until_end_of_turn` (81f44bac-d28c-4dc1-922c-f4ebda817276, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOf11Spec {
    pub cards: String,
    pub keywords: Vec<Value>,
    pub maximum_targets: i64,
    pub op: String,
    pub power: i64,
    pub schema_version: i64,
    pub toughness: i64,
    pub while_source_remains_tapped: bool,
}

pub fn parse_apply_source_characteristics_until_e_11_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOf11Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K11_APPLY_SOURCE_CHARACTERISTICS_UNTIL_KEYS,
        Some(("op", "apply_source_characteristics_until_end_of_turn")),
        "apply_source_characteristics_until_end_of_turn",
    )
}

// 12. `tap` (81f5c70f-fbb1-4b3a-a048-1f4602adfa0e, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_tap_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<TapSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K12_TAP_KEYS,
        Some(("op", "tap")),
        "tap",
    )
}

// 13. `resolve_stack_counter_followup` (81fa8e6a-5fb8-43de-802f-df5b985c6a7d, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterFollowupSpec {
    pub op: String,
    pub result: String,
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
        K13_RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS,
        Some(("op", "resolve_stack_counter_followup")),
        "resolve_stack_counter_followup",
    )
}

// 14. `replacement.zone.external-entry-tapped.v1` (81fdd1c4-d43b-4f8b-8712-7c2bf45a3e0b, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneExternalEntryTappedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_relation: String,
    pub types_any: Vec<Value>,
}

pub fn parse_replacement_zone_external_entry_tapp_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneExternalEntryTappedV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K14_REPLACEMENT_ZONE_EXTERNAL_ENTRY_TA_KEYS,
        Some(("handler_id", "replacement.zone.external-entry-tapped.v1")),
        "replacement.zone.external-entry-tapped.v1",
    )
}

// 15. `ability.static.enchant.v1` (81fe554a-5257-446c-ad53-ee45bf5edb40, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_enchant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticEnchantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K15_ABILITY_STATIC_ENCHANT_V1_KEYS,
        Some(("handler_id", "ability.static.enchant.v1")),
        "ability.static.enchant.v1",
    )
}

// 16. `modify_stats_until_end_of_turn` (82076865-7917-4d3b-8fe8-c21bfcd64d29, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K16_MODIFY_STATS_UNTIL_END_OF_TURN_KEYS,
        Some(("op", "modify_stats_until_end_of_turn")),
        "modify_stats_until_end_of_turn",
    )
}

// 17. `place_counters` (8215f4a2-7131-426b-ad9c-6427caabd715, `ability:ab3`)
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
        K17_PLACE_COUNTERS_KEYS,
        Some(("op", "place_counters")),
        "place_counters",
    )
}

// 18. `mill` (82184f0a-54a1-4ae0-9b99-2b3450c6e544, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_mill_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MillSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K18_MILL_KEYS,
        Some(("op", "mill")),
        "mill",
    )
}

// 19. `apply_source_characteristics_until_end_of_turn` (821ce349-5379-4415-89e2-224e21dda24b, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOf19Spec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: i64,
}

pub fn parse_apply_source_characteristics_until_e_19_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOf19Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K19_APPLY_SOURCE_CHARACTERISTICS_UNTIL_KEYS,
        Some(("op", "apply_source_characteristics_until_end_of_turn")),
        "apply_source_characteristics_until_end_of_turn",
    )
}

// 20. `cast_targeted_graveyard_spell` (821e8648-222c-4b33-a8bd-e8bfff7dcd9e, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastTargetedGraveyardSpellSpec {
    pub any_type_paid_cast_version: i64,
    pub card: String,
    pub exile_on_graveyard: bool,
    pub op: String,
    pub owner_relation: String,
    pub player: String,
}

pub fn parse_cast_targeted_graveyard_spell_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastTargetedGraveyardSpellSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K20_CAST_TARGETED_GRAVEYARD_SPELL_KEYS,
        Some(("op", "cast_targeted_graveyard_spell")),
        "cast_targeted_graveyard_spell",
    )
}

// 21. `casting.kicker.variable-mana.v1` (8222321f-b74d-4f74-9ee7-79455433345a, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingKickerVariableManaV1Spec {
    pub event: String,
    pub handler_id: String,
    pub kicker: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_casting_kicker_variable_mana_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingKickerVariableManaV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K21_CASTING_KICKER_VARIABLE_MANA_V1_KEYS,
        Some(("handler_id", "casting.kicker.variable-mana.v1")),
        "casting.kicker.variable-mana.v1",
    )
}

// 22. `phase_out_permanent` (82246ef2-4267-4daf-9463-908c2e142e7d, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseOutPermanentSpec {
    pub op: String,
    pub schema_version: i64,
    pub subject: String,
}

pub fn parse_phase_out_permanent_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PhaseOutPermanentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K22_PHASE_OUT_PERMANENT_KEYS,
        Some(("op", "phase_out_permanent")),
        "phase_out_permanent",
    )
}

// 23. `offer_optional_mana_payment` (8229954b-e1ef-4503-8443-2356e2a87663, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub reflexive_program: Value,
    pub schema_version: i64,
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K23_OFFER_OPTIONAL_MANA_PAYMENT_KEYS,
        Some(("op", "offer_optional_mana_payment")),
        "offer_optional_mana_payment",
    )
}

// 24. `apply_source_characteristics_until_end_of_turn` (822b6d56-939a-42b9-b50c-9a8ba50ec3ad, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOf24Spec {
    pub card: String,
    pub characteristics: Value,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_apply_source_characteristics_until_e_24_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOf24Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K24_APPLY_SOURCE_CHARACTERISTICS_UNTIL_KEYS,
        Some(("op", "apply_source_characteristics_until_end_of_turn")),
        "apply_source_characteristics_until_end_of_turn",
    )
}

// 25. `ability.static.as-unblocked-assignment.v1` (822cecd9-f93e-4fd4-a496-9bec653b4099, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticAsUnblockedAssignmentV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_as_unblocked_assignme_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticAsUnblockedAssignmentV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K25_ABILITY_STATIC_AS_UNBLOCKED_ASSIGN_KEYS,
        Some(("handler_id", "ability.static.as-unblocked-assignment.v1")),
        "ability.static.as-unblocked-assignment.v1",
    )
}

// 26. `choose_permanents_to_keep_by_type` (822ef47e-3f1b-40a6-8c5c-fea3d7deba5b, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChoosePermanentsToKeepByTypeSpec {
    pub mode: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_choose_permanents_to_keep_by_type_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChoosePermanentsToKeepByTypeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K26_CHOOSE_PERMANENTS_TO_KEEP_BY_TYPE_KEYS,
        Some(("op", "choose_permanents_to_keep_by_type")),
        "choose_permanents_to_keep_by_type",
    )
}

// 27. `activation.catalog.pinned.v1` (823006a8-098c-457a-8546-77ae2457c459, `ability:catalog:front:ab3`)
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
        K27_ACTIVATION_CATALOG_PINNED_V1_KEYS,
        Some(("handler_id", "activation.catalog.pinned.v1")),
        "activation.catalog.pinned.v1",
    )
}

// 28. `place_counters` (82321fa9-7a95-4c9d-988e-2140eaf1a083, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters28Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_28_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCounters28Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K28_PLACE_COUNTERS_KEYS,
        Some(("op", "place_counters")),
        "place_counters",
    )
}

// 29. `ability.static.protection.v1` (82344b5b-7cd9-460d-9966-f09432ed8e59, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticProtectionV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_protection_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticProtectionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K29_ABILITY_STATIC_PROTECTION_V1_KEYS,
        Some(("handler_id", "ability.static.protection.v1")),
        "ability.static.protection.v1",
    )
}

// 30. `draw` (82406175-63b3-4972-be8b-db0e70c908cb, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

pub fn parse_draw_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DrawSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K30_DRAW_KEYS,
        Some(("op", "draw")),
        "draw",
    )
}

// 31. `move_public_zone_set` (8241277d-654f-4985-9d49-a22c1e59eec2, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpec {
    pub op: String,
    pub set: Value,
    pub source: String,
}

pub fn parse_move_public_zone_set_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MovePublicZoneSetSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K31_MOVE_PUBLIC_ZONE_SET_KEYS,
        Some(("op", "move_public_zone_set")),
        "move_public_zone_set",
    )
}

// 32. `activation.catalog.pinned.v1` (8242cd78-6675-43b5-8924-0a88c3aa6f76, `ability:catalog:front:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV132Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_32_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV132Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K32_ACTIVATION_CATALOG_PINNED_V1_KEYS,
        Some(("handler_id", "activation.catalog.pinned.v1")),
        "activation.catalog.pinned.v1",
    )
}

// 33. `continuous.ability.fixed-query-keyword-grant.v1` (824abca7-b5e2-4ddb-ac7d-b7d04758a3c9, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrSpec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_fixed_query_keywo_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K33_CONTINUOUS_ABILITY_FIXED_QUERY_KEY_KEYS,
        Some(("handler_id", "continuous.ability.fixed-query-keyword-grant.v1")),
        "continuous.ability.fixed-query-keyword-grant.v1",
    )
}

// 34. `activation.catalog.pinned.v1` (8255a797-ddd3-4db0-a3f5-dd8f38c3b908, `ability:catalog:front:ab4`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV134Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_34_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV134Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K34_ACTIVATION_CATALOG_PINNED_V1_KEYS,
        Some(("handler_id", "activation.catalog.pinned.v1")),
        "activation.catalog.pinned.v1",
    )
}

// 35. `regenerate` (8262dbb3-7abb-4de8-9a1d-edee71906a10, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RegenerateSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_regenerate_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RegenerateSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K35_REGENERATE_KEYS,
        Some(("op", "regenerate")),
        "regenerate",
    )
}

// 36. `ability.static.declaration-restriction.v1` (8267561e-bc25-4aaa-8242-f6d7ec88143e, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionVSpec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_declaration_restricti_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionVSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K36_ABILITY_STATIC_DECLARATION_RESTRIC_KEYS,
        Some(("handler_id", "ability.static.declaration-restriction.v1")),
        "ability.static.declaration-restriction.v1",
    )
}

// 37. `printed-keyword-list-v1` (826a0db6-195a-4697-9bd6-f544b279e3cf, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1Spec {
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
    pub source_span: Value,
    pub template_id: String,
}

pub fn parse_printed_keyword_list_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PrintedKeywordListV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K37_PRINTED_KEYWORD_LIST_V1_KEYS,
        Some(("template_id", "printed-keyword-list-v1")),
        "printed-keyword-list-v1",
    )
}

// 38. `ability.activated.mana.fixed-output.v1` (826d4279-1576-4898-a1c2-26fd547fb0d0, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output__spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K38_ABILITY_ACTIVATED_MANA_FIXED_OUTPU_KEYS,
        Some(("handler_id", "ability.activated.mana.fixed-output.v1")),
        "ability.activated.mana.fixed-output.v1",
    )
}

// 39. `ability.activated.mana.public-quantity.v1` (826e6a6f-3b66-4225-87ee-04e345e047b3, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV139Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_public_quanti_39_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaPublicQuantityV139Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K39_ABILITY_ACTIVATED_MANA_PUBLIC_QUAN_KEYS,
        Some(("handler_id", "ability.activated.mana.public-quantity.v1")),
        "ability.activated.mana.public-quantity.v1",
    )
}

// 40. `replacement.zone.riot-entry-choice.v1` (827b3ed0-09b3-4d89-8b81-dd89cc002782, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneRiotEntryChoiceV1Spec {
    pub alternative_keyword: String,
    pub amount: i64,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_riot_entry_choice_v_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneRiotEntryChoiceV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K40_REPLACEMENT_ZONE_RIOT_ENTRY_CHOICE_KEYS,
        Some(("handler_id", "replacement.zone.riot-entry-choice.v1")),
        "replacement.zone.riot-entry-choice.v1",
    )
}

// 41. `ability.activated.mana.fixed-result.v2` (82800275-1edf-4aa0-af9e-59dea82d7c6a, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedResultV2Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_result__spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedResultV2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K41_ABILITY_ACTIVATED_MANA_FIXED_RESUL_KEYS,
        Some(("handler_id", "ability.activated.mana.fixed-result.v2")),
        "ability.activated.mana.fixed-result.v2",
    )
}

// 42. `ability.activated.mana.fixed-output.v1` (8281f2b9-e81b-48da-812a-8713b2adf8ab, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV142Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output__42_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV142Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K42_ABILITY_ACTIVATED_MANA_FIXED_OUTPU_KEYS,
        Some(("handler_id", "ability.activated.mana.fixed-output.v1")),
        "ability.activated.mana.fixed-output.v1",
    )
}

// 43. `choose_linked_graveyard_exile` (8284c6ae-d86e-4f72-81da-7d3f9861fd12, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseLinkedGraveyardExileSpec {
    pub binding_id: String,
    pub graveyard_return_key: String,
    pub linked_graveyard_combat: String,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_choose_linked_graveyard_exile_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseLinkedGraveyardExileSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K43_CHOOSE_LINKED_GRAVEYARD_EXILE_KEYS,
        Some(("op", "choose_linked_graveyard_exile")),
        "choose_linked_graveyard_exile",
    )
}

// 44. `move` (829436df-a48b-4535-84ec-64682a16949b, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveSpec {
    pub card: Value,
    pub destination: String,
    pub op: String,
    pub position: i64,
}

pub fn parse_move_val_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MoveSpec> {
    parse_strict_typed(
        schema_version,
        value,
        K44_MOVE_VAL_KEYS,
        Some(("op", "move")),
        "move",
    )
}

// 45. `ability.static.enchant.v1` (829a4110-9209-45e9-b1a5-25e005711118, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV145Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_enchant_v1_45_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticEnchantV145Spec> {
    parse_strict_typed(
        schema_version,
        value,
        K45_ABILITY_STATIC_ENCHANT_V1_KEYS,
        Some(("handler_id", "ability.static.enchant.v1")),
        "ability.static.enchant.v1",
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_version_below_6() {
        let sample = json!({
  "affects_abilities": false,
  "chosen_name": false,
  "condition": "caster_land_mana_value_limit",
  "event": "cast.static.rule",
  "handler_id": "rule.cast.prohibition.fixed-public.v1",
  "kind": "cast_prohibition",
  "maximum_per_turn": null,
  "origin_zones": [],
  "player_scope": "source_opponents",
  "required_enchant_spec": null,
  "schema_version": 1,
  "spell_queries": [
    {
      "colors_all": [],
      "colors_any": [],
      "controller": null,
      "exclude_ref": null,
      "excluded_types": [
        "creature",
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
      "types_any": [],
      "zones": []
    }
  ]
});
        let err = parse_rule_cast_prohibition_fixed_public_v_spec(5, &sample).expect_err("schema 5 must fail");
        assert!(format!("{err}").contains("schema_version >= 6"));
    }

    #[test]
    fn rejects_unknown_extra_key() {
        let mut sample = json!({
  "affects_abilities": false,
  "chosen_name": false,
  "condition": "caster_land_mana_value_limit",
  "event": "cast.static.rule",
  "handler_id": "rule.cast.prohibition.fixed-public.v1",
  "kind": "cast_prohibition",
  "maximum_per_turn": null,
  "origin_zones": [],
  "player_scope": "source_opponents",
  "required_enchant_spec": null,
  "schema_version": 1,
  "spell_queries": [
    {
      "colors_all": [],
      "colors_any": [],
      "controller": null,
      "exclude_ref": null,
      "excluded_types": [
        "creature",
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
      "types_any": [],
      "zones": []
    }
  ]
});
        sample.as_object_mut().unwrap().insert("__extra__".to_string(), json!(1));
        assert!(parse_rule_cast_prohibition_fixed_public_v_spec(6, &sample).is_err());
    }

    #[test]
    fn rejects_missing_required_key() {
        let mut sample = json!({
  "affects_abilities": false,
  "chosen_name": false,
  "condition": "caster_land_mana_value_limit",
  "event": "cast.static.rule",
  "handler_id": "rule.cast.prohibition.fixed-public.v1",
  "kind": "cast_prohibition",
  "maximum_per_turn": null,
  "origin_zones": [],
  "player_scope": "source_opponents",
  "required_enchant_spec": null,
  "schema_version": 1,
  "spell_queries": [
    {
      "colors_all": [],
      "colors_any": [],
      "controller": null,
      "exclude_ref": null,
      "excluded_types": [
        "creature",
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
      "types_any": [],
      "zones": []
    }
  ]
});
        sample.as_object_mut().unwrap().remove("affects_abilities");
        assert!(parse_rule_cast_prohibition_fixed_public_v_spec(6, &sample).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        assert!(parse_rule_cast_prohibition_fixed_public_v_spec(6, &json!([])).is_err());
        assert!(parse_rule_cast_prohibition_fixed_public_v_spec(6, &json!("bad")).is_err());
    }

    #[test]
    fn rejects_wrong_tag_value() {
        let mut sample = json!({
  "affects_abilities": false,
  "chosen_name": false,
  "condition": "caster_land_mana_value_limit",
  "event": "cast.static.rule",
  "handler_id": "rule.cast.prohibition.fixed-public.v1",
  "kind": "cast_prohibition",
  "maximum_per_turn": null,
  "origin_zones": [],
  "player_scope": "source_opponents",
  "required_enchant_spec": null,
  "schema_version": 1,
  "spell_queries": [
    {
      "colors_all": [],
      "colors_any": [],
      "controller": null,
      "exclude_ref": null,
      "excluded_types": [
        "creature",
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
      "types_any": [],
      "zones": []
    }
  ]
});
        sample.as_object_mut().unwrap().insert("handler_id".to_string(), json!("__wrong_tag__"));
        assert!(parse_rule_cast_prohibition_fixed_public_v_spec(6, &sample).is_err());
    }

    #[test]
    fn parses_group_01_to_09() {
        let n01 = json!({
  "affects_abilities": false,
  "chosen_name": false,
  "condition": "caster_land_mana_value_limit",
  "event": "cast.static.rule",
  "handler_id": "rule.cast.prohibition.fixed-public.v1",
  "kind": "cast_prohibition",
  "maximum_per_turn": null,
  "origin_zones": [],
  "player_scope": "source_opponents",
  "required_enchant_spec": null,
  "schema_version": 1,
  "spell_queries": [
    {
      "colors_all": [],
      "colors_any": [],
      "controller": null,
      "exclude_ref": null,
      "excluded_types": [
        "creature",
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
      "types_any": [],
      "zones": []
    }
  ]
});
        let s01 = parse_rule_cast_prohibition_fixed_public_v_spec(6, &n01).expect("rule.cast.prohibition.fixed-public.v1");
        let rt = serde_json::to_value(&s01).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 12);
        let n02 = json!({
  "form": "chosen_opponent_creature_to_controlled",
  "from_ref": "$target.0",
  "op": "move_fixed_counter",
  "player": "$controller",
  "schema_version": 5,
  "to_ref": "$target.1"
});
        let s02 = parse_move_fixed_counter_spec(6, &n02).expect("move_fixed_counter");
        let rt = serde_json::to_value(&s02).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 6);
        let n03 = json!({
  "chosen_source": "$target.0",
  "damage_kind": "combat",
  "duration": "until_end_of_turn",
  "mode": "all",
  "op": "create_damage_prevention_shield",
  "source": "$source",
  "source_predicate": {
    "colors_all": [],
    "colors_any": [],
    "controller": null,
    "exclude_ref": null,
    "excluded_types": [],
    "include_phased_out": false,
    "keywords_all": [],
    "known_to_actor": true,
    "owner": null,
    "subtypes_all": [],
    "supertypes_all": [],
    "tapped": null,
    "token": null,
    "types_all": [],
    "types_any": [],
    "zones": [
      "battlefield"
    ]
  },
  "subject": "*"
});
        let s03 = parse_create_damage_prevention_shield_spec(6, &n03).expect("create_damage_prevention_shield");
        let rt = serde_json::to_value(&s03).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 8);
        let n04 = json!({
  "ability": {
    "costs": {
      "ability_id": "ab1",
      "cost_text": "{T}",
      "effect_text": "Add {U} for each counter on Nardole. Spend this mana only to cast noncreature spells.",
      "life_payment": 0,
      "line_index": 0,
      "mana_cost": {
        "B": 0,
        "C": 0,
        "G": 0,
        "GENERIC": 0,
        "R": 0,
        "U": 0,
        "W": 0
      },
      "modes": [
        {
          "bundle": {
            "B": 0,
            "C": 0,
            "G": 1,
            "R": 0,
            "U": 0,
            "W": 0
          }
        }
      ],
      "oracle_line": "{T}: Add {U} for each counter on Nardole. Spend this mana only to cast noncreature spells.",
      "sacrifice_source": false,
      "tap_source": true
    },
    "output": {
      "amount": {
        "counter_name": null,
        "exclude_attached_object": false,
        "exclude_source": false,
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": null,
        "reduction": "total_counters",
        "schema_version": 2,
        "scope": "source_counter"
      },
      "colors": [
        "U"
      ],
      "kind": "public_quantity_mana",
      "restriction": "mana-restriction-v1|spell.types_none=creature",
      "schema_version": 1,
      "selection": "fixed"
    }
  },
  "event": "activate",
  "handler_id": "ability.activated.mana.public-quantity.v1",
  "schema_version": 1
});
        let s04 = parse_ability_activated_mana_public_quanti_spec(6, &n04).expect("ability.activated.mana.public-quantity.v1");
        let rt = serde_json::to_value(&s04).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n05 = json!({
  "count": {
    "maximum": 1,
    "minimum": 1
  },
  "destination": "hand",
  "op": "search",
  "reveal": false,
  "schema_version": 2,
  "selector": {},
  "shuffle_after": true,
  "shuffle_before_placement": false,
  "zone": "library"
});
        let s05 = parse_search_spec(6, &n05).expect("search");
        let rt = serde_json::to_value(&s05).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 9);
        let n06 = json!({
  "count": {
    "maximum": 1,
    "minimum": 1
  },
  "destination": "hand",
  "op": "search",
  "reveal": false,
  "schema_version": 2,
  "selector": {},
  "shuffle_after": true,
  "shuffle_before_placement": false,
  "zone": "library"
});
        let s06 = parse_search_06_spec(6, &n06).expect("search");
        let rt = serde_json::to_value(&s06).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 9);
        let n07 = json!({
  "card": "$source.zone_object",
  "characteristics": {
    "protection_color": null,
    "settings": {
      "base_power": 4,
      "base_toughness": 4,
      "card_types": [
        "Creature"
      ],
      "colors": null,
      "creature_subtypes": [
        "Phyrexian",
        "Horror"
      ],
      "keywords": [
        "Flying"
      ],
      "remove_all_abilities": false,
      "retain_creature_subtypes": false,
      "retain_types": false,
      "schema_version": 2
    }
  },
  "op": "apply_source_characteristics_until_end_of_turn",
  "schema_version": 17
});
        let s07 = parse_apply_source_characteristics_until_e_spec(6, &n07).expect("apply_source_characteristics_until_end_of_turn");
        let rt = serde_json::to_value(&s07).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n08 = json!({
  "count": {
    "maximum": 1,
    "minimum": 1
  },
  "destination": "hand",
  "op": "search",
  "qualification": {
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
      "types_all": [],
      "types_any": [],
      "zones": [
        "library"
      ]
    },
    "schema_version": 3,
    "type_or_keyword": {
      "keyword": "flash",
      "type": "instant"
    }
  },
  "reveal": true,
  "schema_version": 7,
  "selector": {
    "predicate": "qualified_library_query"
  },
  "shuffle_after": true,
  "zone": "library"
});
        let s08 = parse_search_08_spec(6, &n08).expect("search");
        let rt = serde_json::to_value(&s08).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 9);
        let n09 = json!({
  "event": "characteristics.evaluate",
  "handler_id": "ability.static.target-prohibition.v1",
  "restrictions": [
    {
      "affected": "controlled_creatures",
      "colors_any": [
        "U"
      ],
      "colors_none": [],
      "controller_relation": "any",
      "kinds": [
        "spell"
      ],
      "schema_version": 1,
      "subtypes_all": [],
      "types_all": []
    },
    {
      "affected": "controlled_creatures",
      "colors_any": [
        "U"
      ],
      "colors_none": [],
      "controller_relation": "any",
      "kinds": [
        "ability"
      ],
      "schema_version": 1,
      "subtypes_all": [],
      "types_all": []
    }
  ],
  "schema_version": 1
});
        let s09 = parse_ability_static_target_prohibition_v1_spec(6, &n09).expect("ability.static.target-prohibition.v1");
        let rt = serde_json::to_value(&s09).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
    }

    #[test]
    fn parses_group_10_to_18() {
        let n10 = json!({
  "card": "$target.0",
  "op": "shuffle_into_library"
});
        let s10 = parse_shuffle_into_library_spec(6, &n10).expect("shuffle_into_library");
        let rt = serde_json::to_value(&s10).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 2);
        let n11 = json!({
  "cards": "$targets",
  "keywords": [],
  "maximum_targets": 1,
  "op": "apply_source_characteristics_until_end_of_turn",
  "power": 1,
  "schema_version": 6,
  "toughness": -1,
  "while_source_remains_tapped": true
});
        let s11 = parse_apply_source_characteristics_until_e_11_spec(6, &n11).expect("apply_source_characteristics_until_end_of_turn");
        let rt = serde_json::to_value(&s11).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 8);
        let n12 = json!({
  "card": "$target.0",
  "op": "tap"
});
        let s12 = parse_tap_spec(6, &n12).expect("tap");
        let rt = serde_json::to_value(&s12).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 2);
        let n13 = json!({
  "op": "resolve_stack_counter_followup",
  "result": "treasure",
  "schema_version": 3,
  "stack": "$target.0"
});
        let s13 = parse_resolve_stack_counter_followup_spec(6, &n13).expect("resolve_stack_counter_followup");
        let rt = serde_json::to_value(&s13).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n14 = json!({
  "event": "zone.change",
  "handler_id": "replacement.zone.external-entry-tapped.v1",
  "schema_version": 1,
  "source_relation": "opponents",
  "types_any": [
    "artifact",
    "creature",
    "land"
  ]
});
        let s14 = parse_replacement_zone_external_entry_tapp_spec(6, &n14).expect("replacement.zone.external-entry-tapped.v1");
        let rt = serde_json::to_value(&s14).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 5);
        let n15 = json!({
  "event": "continuous",
  "fragment": {
    "kind": "enchant",
    "value": {
      "controller_relation": "any",
      "object_kind": "creature",
      "schema_version": 1
    }
  },
  "handler_id": "ability.static.enchant.v1",
  "schema_version": 1
});
        let s15 = parse_ability_static_enchant_v1_spec(6, &n15).expect("ability.static.enchant.v1");
        let rt = serde_json::to_value(&s15).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n16 = json!({
  "card": "$target.0",
  "op": "modify_stats_until_end_of_turn",
  "power": -3,
  "toughness": -3
});
        let s16 = parse_modify_stats_until_end_of_turn_spec(6, &n16).expect("modify_stats_until_end_of_turn");
        let rt = serde_json::to_value(&s16).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n17 = json!({
  "amount": 5,
  "card": "$source.zone_object",
  "counter": "+1/+1",
  "op": "place_counters",
  "source": "$source"
});
        let s17 = parse_place_counters_spec(6, &n17).expect("place_counters");
        let rt = serde_json::to_value(&s17).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 5);
        let n18 = json!({
  "count": {
    "binding_id": null,
    "characteristic": null,
    "coefficient": 1,
    "history_fact": null,
    "kind": "scalar_effect_amount",
    "origin": "committed_event_amount",
    "schema_version": 1
  },
  "op": "mill",
  "player": "$context.target"
});
        let s18 = parse_mill_spec(6, &n18).expect("mill");
        let rt = serde_json::to_value(&s18).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 3);
    }

    #[test]
    fn parses_group_19_to_27() {
        let n19 = json!({
  "base_power": null,
  "base_toughness": null,
  "card": "$source.zone_object",
  "keywords": [],
  "op": "apply_source_characteristics_until_end_of_turn",
  "power": 1,
  "set_card_types": null,
  "set_colors": null,
  "set_subtypes": null,
  "toughness": -1
});
        let s19 = parse_apply_source_characteristics_until_e_19_spec(6, &n19).expect("apply_source_characteristics_until_end_of_turn");
        let rt = serde_json::to_value(&s19).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 10);
        let n20 = json!({
  "any_type_paid_cast_version": 1,
  "card": "$target.0",
  "exile_on_graveyard": true,
  "op": "cast_targeted_graveyard_spell",
  "owner_relation": "any",
  "player": "$controller"
});
        let s20 = parse_cast_targeted_graveyard_spell_spec(6, &n20).expect("cast_targeted_graveyard_spell");
        let rt = serde_json::to_value(&s20).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 6);
        let n21 = json!({
  "event": "cast.cost",
  "handler_id": "casting.kicker.variable-mana.v1",
  "kicker": {
    "ability_id": "ab1",
    "allow_zero_x": true,
    "colored_unique_x_only": false,
    "cost_text": "{X}",
    "fixed_mana": {
      "B": 0,
      "C": 0,
      "G": 0,
      "GENERIC": 0,
      "R": 0,
      "U": 0,
      "W": 0
    },
    "line_index": 0,
    "oracle_line": "Kicker {X} (You may pay an additional {X} as you cast this spell.)",
    "schema_version": 1,
    "x_symbols": 1
  },
  "requires_complete_card_program": true,
  "schema_version": 1
});
        let s21 = parse_casting_kicker_variable_mana_v1_spec(6, &n21).expect("casting.kicker.variable-mana.v1");
        let rt = serde_json::to_value(&s21).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 5);
        let n22 = json!({
  "op": "phase_out_permanent",
  "schema_version": 1,
  "subject": "source"
});
        let s22 = parse_phase_out_permanent_spec(6, &n22).expect("phase_out_permanent");
        let rt = serde_json::to_value(&s22).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 3);
        let n23 = json!({
  "op": "offer_optional_mana_payment",
  "payment": {
    "amount": 1,
    "kind": "tap",
    "predicate": {
      "colors_all": [],
      "colors_any": [],
      "controller": "$controller",
      "exclude_ref": "$source.zone_object",
      "excluded_types": [],
      "include_phased_out": false,
      "keywords_all": [],
      "known_to_actor": true,
      "owner": null,
      "subtypes_all": [
        "merfolk"
      ],
      "supertypes_all": [],
      "tapped": false,
      "token": null,
      "types_all": [],
      "types_any": [],
      "zones": [
        "battlefield"
      ]
    },
    "requirements": null,
    "schema_version": 3
  },
  "player": "$controller",
  "reflexive_program": {
    "effects": [
      {
        "card": "$target.0",
        "controller": "$controller",
        "op": "reanimate",
        "tapped": false
      }
    ],
    "kind": "reflexive_trigger_program",
    "mechanic_ids": [
      "fixed-target-reanimation",
      "cr-115-targets"
    ],
    "schema_version": 1,
    "target_schema": {
      "categories": [
        "card"
      ],
      "count": 1,
      "mana_value_max": 3,
      "owner_relation": "you",
      "types_any": [
        "creature"
      ],
      "zones": [
        "graveyard"
      ]
    }
  },
  "schema_version": 4
});
        let s23 = parse_offer_optional_mana_payment_spec(6, &n23).expect("offer_optional_mana_payment");
        let rt = serde_json::to_value(&s23).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 5);
        let n24 = json!({
  "card": "$target.0",
  "characteristics": {
    "base_power": 5,
    "base_toughness": 5,
    "card_types": [
      "Creature"
    ],
    "colors": [
      "U"
    ],
    "creature_subtypes": [
      "Serpent"
    ],
    "keywords": [],
    "remove_all_abilities": false,
    "retain_creature_subtypes": false,
    "retain_types": false,
    "schema_version": 2
  },
  "op": "apply_source_characteristics_until_end_of_turn",
  "schema_version": 2
});
        let s24 = parse_apply_source_characteristics_until_e_24_spec(6, &n24).expect("apply_source_characteristics_until_end_of_turn");
        let rt = serde_json::to_value(&s24).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n25 = json!({
  "event": "characteristics.evaluate",
  "fragment": {
    "kind": "as_unblocked_assignment",
    "value": {
      "schema_version": 1
    }
  },
  "handler_id": "ability.static.as-unblocked-assignment.v1",
  "schema_version": 1
});
        let s25 = parse_ability_static_as_unblocked_assignme_spec(6, &n25).expect("ability.static.as-unblocked-assignment.v1");
        let rt = serde_json::to_value(&s25).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n26 = json!({
  "mode": "creature_or_planeswalker_self_choice",
  "op": "choose_permanents_to_keep_by_type",
  "player": "$controller",
  "schema_version": 3
});
        let s26 = parse_choose_permanents_to_keep_by_type_spec(6, &n26).expect("choose_permanents_to_keep_by_type");
        let rt = serde_json::to_value(&s26).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n27 = json!({
  "ability": {
    "ability_id": "ab3",
    "activation_conditions": [],
    "activation_limit": null,
    "builtin_semantic_key": "builtin:equip",
    "choices": [],
    "color_set_mana_output": null,
    "complex_symbols": [],
    "cost_text": "{2}",
    "crew_threshold": null,
    "discard_source": false,
    "dynamic_mana_output": null,
    "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.",
    "energy_payment": 0,
    "exile_source": false,
    "fixed_mana_outputs": [],
    "generic_reduction_per_legendary_creature": 0,
    "library_search_types": [],
    "life_payment": 0,
    "line_index": 2,
    "loyalty_delta": null,
    "mana": {
      "B": 0,
      "C": 0,
      "G": 0,
      "GENERIC": 2,
      "R": 0,
      "U": 0,
      "W": 0
    },
    "mana_ability": false,
    "mana_spend_restriction": null,
    "oracle_line": "Equip {2}",
    "sacrifice_source": false,
    "schema_version": 1,
    "sorcery_speed": true,
    "tap_source": false,
    "target_schema": {
      "categories": [
        "permanent"
      ],
      "controller": "you",
      "count": 1,
      "creature": true,
      "zones": [
        "battlefield"
      ]
    },
    "uncompiled_costs": [],
    "untap_source": false,
    "zones": [
      "battlefield"
    ]
  },
  "event": "activate",
  "handler_id": "activation.catalog.pinned.v1",
  "schema_version": 1
});
        let s27 = parse_activation_catalog_pinned_v1_spec(6, &n27).expect("activation.catalog.pinned.v1");
        let rt = serde_json::to_value(&s27).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
    }

    #[test]
    fn parses_group_28_to_36() {
        let n28 = json!({
  "amount": 1,
  "card": "$target.0",
  "counter": "shadow",
  "op": "place_counters",
  "source": "$source"
});
        let s28 = parse_place_counters_28_spec(6, &n28).expect("place_counters");
        let rt = serde_json::to_value(&s28).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 5);
        let n29 = json!({
  "event": "continuous",
  "fragment": {
    "kind": "protection",
    "value": {
      "quality": "W",
      "quality_kind": "color",
      "schema_version": 1
    }
  },
  "handler_id": "ability.static.protection.v1",
  "schema_version": 1
});
        let s29 = parse_ability_static_protection_v1_spec(6, &n29).expect("ability.static.protection.v1");
        let rt = serde_json::to_value(&s29).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n30 = json!({
  "count": 1,
  "op": "draw",
  "player": "$controller",
  "private": true
});
        let s30 = parse_draw_spec(6, &n30).expect("draw");
        let rt = serde_json::to_value(&s30).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n31 = json!({
  "op": "move_public_zone_set",
  "set": {
    "battlefield_controller": "owner",
    "battlefield_tapped": true,
    "destination": "battlefield",
    "exclude_source": false,
    "origin": "graveyard",
    "query": {
      "colorless": null,
      "colors_all": [],
      "colors_any": [],
      "controller": null,
      "exclude_ref": null,
      "excluded_subtypes": [],
      "excluded_types": [],
      "include_phased_out": false,
      "keywords_all": [],
      "known_to_actor": null,
      "owner": null,
      "state_predicate": null,
      "subtypes_all": [],
      "subtypes_any": [
        "zombie"
      ],
      "supertypes_all": [],
      "tapped": null,
      "token": false,
      "types_all": [
        "creature"
      ],
      "types_any": [],
      "zones": [
        "graveyard"
      ]
    },
    "relation_axis": "owner",
    "schema_version": 3,
    "seat_relation": "actor",
    "target_seat": null
  },
  "source": "$source"
});
        let s31 = parse_move_public_zone_set_spec(6, &n31).expect("move_public_zone_set");
        let rt = serde_json::to_value(&s31).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 3);
        let n32 = json!({
  "ability": {
    "ability_id": "ab3",
    "activation_conditions": [],
    "activation_limit": null,
    "builtin_semantic_key": "builtin:equip",
    "choices": [],
    "color_set_mana_output": null,
    "complex_symbols": [],
    "cost_text": "{3}",
    "crew_threshold": null,
    "discard_source": false,
    "dynamic_mana_output": null,
    "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.",
    "energy_payment": 0,
    "exile_source": false,
    "fixed_mana_outputs": [],
    "generic_reduction_per_legendary_creature": 0,
    "library_search_types": [],
    "life_payment": 0,
    "line_index": 2,
    "loyalty_delta": null,
    "mana": {
      "B": 0,
      "C": 0,
      "G": 0,
      "GENERIC": 3,
      "R": 0,
      "U": 0,
      "W": 0
    },
    "mana_ability": false,
    "mana_spend_restriction": null,
    "oracle_line": "Equip {3}",
    "sacrifice_source": false,
    "schema_version": 1,
    "sorcery_speed": true,
    "tap_source": false,
    "target_schema": {
      "categories": [
        "permanent"
      ],
      "controller": "you",
      "count": 1,
      "creature": true,
      "zones": [
        "battlefield"
      ]
    },
    "uncompiled_costs": [],
    "untap_source": false,
    "zones": [
      "battlefield"
    ]
  },
  "event": "activate",
  "handler_id": "activation.catalog.pinned.v1",
  "schema_version": 1
});
        let s32 = parse_activation_catalog_pinned_v1_32_spec(6, &n32).expect("activation.catalog.pinned.v1");
        let rt = serde_json::to_value(&s32).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n33 = json!({
  "condition": {
    "exclude_source": false,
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
    "target_controller": "source_controller"
  },
  "event": "characteristics.evaluate",
  "handler_id": "continuous.ability.fixed-query-keyword-grant.v1",
  "modifier": {
    "add_abilities": [
      "Haste"
    ]
  },
  "schema_version": 1
});
        let s33 = parse_continuous_ability_fixed_query_keywo_spec(6, &n33).expect("continuous.ability.fixed-query-keyword-grant.v1");
        let rt = serde_json::to_value(&s33).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 5);
        let n34 = json!({
  "ability": {
    "ability_id": "ab4",
    "activation_conditions": [],
    "activation_limit": null,
    "builtin_semantic_key": "builtin:equip",
    "choices": [],
    "color_set_mana_output": null,
    "complex_symbols": [],
    "cost_text": "{2}",
    "crew_threshold": null,
    "discard_source": false,
    "dynamic_mana_output": null,
    "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.",
    "energy_payment": 0,
    "exile_source": false,
    "fixed_mana_outputs": [],
    "generic_reduction_per_legendary_creature": 0,
    "library_search_types": [],
    "life_payment": 0,
    "line_index": 3,
    "loyalty_delta": null,
    "mana": {
      "B": 0,
      "C": 0,
      "G": 0,
      "GENERIC": 2,
      "R": 0,
      "U": 0,
      "W": 0
    },
    "mana_ability": false,
    "mana_spend_restriction": null,
    "oracle_line": "Equip {2}",
    "sacrifice_source": false,
    "schema_version": 1,
    "sorcery_speed": true,
    "tap_source": false,
    "target_schema": {
      "categories": [
        "permanent"
      ],
      "controller": "you",
      "count": 1,
      "creature": true,
      "zones": [
        "battlefield"
      ]
    },
    "uncompiled_costs": [],
    "untap_source": false,
    "zones": [
      "battlefield"
    ]
  },
  "event": "activate",
  "handler_id": "activation.catalog.pinned.v1",
  "schema_version": 1
});
        let s34 = parse_activation_catalog_pinned_v1_34_spec(6, &n34).expect("activation.catalog.pinned.v1");
        let rt = serde_json::to_value(&s34).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n35 = json!({
  "card": "$target.0",
  "op": "regenerate"
});
        let s35 = parse_regenerate_spec(6, &n35).expect("regenerate");
        let rt = serde_json::to_value(&s35).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 2);
        let n36 = json!({
  "event": "combat.declaration",
  "fragment": {
    "kind": "declaration_restriction",
    "value": {
      "applies_when_condition": true,
      "condition": {
        "kind": "player_state",
        "player": "defending_player",
        "state": "most_creatures"
      },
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
      "scope": "source_option",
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
      "template_id": "intrinsic-defender-most-creatures-v1"
    }
  },
  "handler_id": "ability.static.declaration-restriction.v1",
  "schema_version": 1
});
        let s36 = parse_ability_static_declaration_restricti_spec(6, &n36).expect("ability.static.declaration-restriction.v1");
        let rt = serde_json::to_value(&s36).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
    }

    #[test]
    fn parses_group_37_to_45() {
        let n37 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "fb035d76f251fe00bd6f41da7fc66d6db973dd76579990b65744f5c400fa5959",
  "source_oracle_hash": "c71d669aae8806e99d70b128ad9b89f82e71f45a611ef4d52eeb4a5a1deb86eb",
  "source_rulings_hash": "ceb54930e6214a84117222c3e1f1fc639c65624d692fa5d9419acdada3e2d23a",
  "source_span": {
    "end": 6,
    "line": 1,
    "start": 0
  },
  "template_id": "printed-keyword-list-v1"
});
        let s37 = parse_printed_keyword_list_v1_spec(6, &n37).expect("printed-keyword-list-v1");
        let rt = serde_json::to_value(&s37).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 12);
        let n38 = json!({
  "ability": {
    "ability_id": "ab2",
    "cost_text": "Pay 3 life",
    "effect_text": "Add {R}.",
    "life_payment": 3,
    "line_index": 1,
    "mana_cost": {
      "B": 0,
      "C": 0,
      "G": 0,
      "GENERIC": 0,
      "R": 0,
      "U": 0,
      "W": 0
    },
    "modes": [
      {
        "bundle": {
          "B": 0,
          "C": 0,
          "G": 0,
          "R": 1,
          "U": 0,
          "W": 0
        }
      }
    ],
    "oracle_line": "Pay 3 life: Add {R}.",
    "sacrifice_source": false,
    "tap_source": false
  },
  "event": "activate",
  "handler_id": "ability.activated.mana.fixed-output.v1",
  "schema_version": 1
});
        let s38 = parse_ability_activated_mana_fixed_output__spec(6, &n38).expect("ability.activated.mana.fixed-output.v1");
        let rt = serde_json::to_value(&s38).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n39 = json!({
  "ability": {
    "costs": {
      "ability_id": "ab2",
      "cost_text": "{T}",
      "effect_text": "Add an amount of {G} equal to the greatest power among creatures you control.",
      "life_payment": 0,
      "line_index": 1,
      "mana_cost": {
        "B": 0,
        "C": 0,
        "G": 0,
        "GENERIC": 0,
        "R": 0,
        "U": 0,
        "W": 0
      },
      "modes": [
        {
          "bundle": {
            "B": 0,
            "C": 0,
            "G": 1,
            "R": 0,
            "U": 0,
            "W": 0
          }
        }
      ],
      "oracle_line": "{T}: Add an amount of {G} equal to the greatest power among creatures you control.",
      "sacrifice_source": false,
      "tap_source": true
    },
    "output": {
      "amount": {
        "aggregate": {
          "characteristic": "power",
          "controller_relation": "source_controller",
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
          "reduction": "maximum",
          "schema_version": 1
        },
        "binding_id": null,
        "characteristic": null,
        "coefficient": 1,
        "history_fact": null,
        "kind": "scalar_effect_amount",
        "origin": "public_characteristic_aggregate",
        "schema_version": 3
      },
      "colors": [
        "G"
      ],
      "kind": "public_quantity_mana",
      "restriction": null,
      "schema_version": 1,
      "selection": "fixed"
    }
  },
  "event": "activate",
  "handler_id": "ability.activated.mana.public-quantity.v1",
  "schema_version": 1
});
        let s39 = parse_ability_activated_mana_public_quanti_39_spec(6, &n39).expect("ability.activated.mana.public-quantity.v1");
        let rt = serde_json::to_value(&s39).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n40 = json!({
  "alternative_keyword": "haste",
  "amount": 1,
  "counter_name": "+1/+1",
  "event": "zone.change",
  "handler_id": "replacement.zone.riot-entry-choice.v1",
  "rule_id": "702.136a",
  "schema_version": 1
});
        let s40 = parse_replacement_zone_riot_entry_choice_v_spec(6, &n40).expect("replacement.zone.riot-entry-choice.v1");
        let rt = serde_json::to_value(&s40).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 7);
        let n41 = json!({
  "ability": {
    "ability_id": "ab1",
    "cost_text": "{T}",
    "effect_text": "Add one mana of any color. Put a pressure counter on this artifact.",
    "life_payment": 0,
    "line_index": 0,
    "mana_cost": {
      "B": 0,
      "C": 0,
      "G": 0,
      "GENERIC": 0,
      "R": 0,
      "U": 0,
      "W": 0
    },
    "modes": [
      {
        "bundle": {
          "B": 0,
          "C": 0,
          "G": 0,
          "R": 0,
          "U": 0,
          "W": 1
        }
      },
      {
        "bundle": {
          "B": 0,
          "C": 0,
          "G": 0,
          "R": 0,
          "U": 1,
          "W": 0
        }
      },
      {
        "bundle": {
          "B": 1,
          "C": 0,
          "G": 0,
          "R": 0,
          "U": 0,
          "W": 0
        }
      },
      {
        "bundle": {
          "B": 0,
          "C": 0,
          "G": 0,
          "R": 1,
          "U": 0,
          "W": 0
        }
      },
      {
        "bundle": {
          "B": 0,
          "C": 0,
          "G": 1,
          "R": 0,
          "U": 0,
          "W": 0
        }
      }
    ],
    "oracle_line": "{T}: Add one mana of any color. Put a pressure counter on this artifact.",
    "result": {
      "amount": 1,
      "counter_name": "pressure",
      "kind": "place_mana_pressure_counter",
      "schema_version": 11
    },
    "sacrifice_source": false,
    "tap_source": true
  },
  "event": "activate",
  "handler_id": "ability.activated.mana.fixed-result.v2",
  "schema_version": 2
});
        let s41 = parse_ability_activated_mana_fixed_result__spec(6, &n41).expect("ability.activated.mana.fixed-result.v2");
        let rt = serde_json::to_value(&s41).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n42 = json!({
  "ability": {
    "ability_id": "ab2",
    "cost_text": "{T}",
    "effect_text": "Add {R} or {G}.",
    "life_payment": 0,
    "line_index": 1,
    "mana_cost": {
      "B": 0,
      "C": 0,
      "G": 0,
      "GENERIC": 0,
      "R": 0,
      "U": 0,
      "W": 0
    },
    "modes": [
      {
        "bundle": {
          "B": 0,
          "C": 0,
          "G": 0,
          "R": 1,
          "U": 0,
          "W": 0
        }
      },
      {
        "bundle": {
          "B": 0,
          "C": 0,
          "G": 1,
          "R": 0,
          "U": 0,
          "W": 0
        }
      }
    ],
    "oracle_line": "{T}: Add {R} or {G}.",
    "sacrifice_source": false,
    "tap_source": true
  },
  "event": "activate",
  "handler_id": "ability.activated.mana.fixed-output.v1",
  "schema_version": 1
});
        let s42 = parse_ability_activated_mana_fixed_output__42_spec(6, &n42).expect("ability.activated.mana.fixed-output.v1");
        let rt = serde_json::to_value(&s42).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n43 = json!({
  "binding_id": "ability-exile:00f8498147ad876308c3654a",
  "graveyard_return_key": "8284c6ae-d86e-4f72-81da-7d3f9861fd12:trigger:front:n4",
  "linked_graveyard_combat": "opponents",
  "op": "choose_linked_graveyard_exile",
  "schema_version": 1
});
        let s43 = parse_choose_linked_graveyard_exile_spec(6, &n43).expect("choose_linked_graveyard_exile");
        let rt = serde_json::to_value(&s43).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 5);
        let n44 = json!({
  "card": {
    "kind": "source_attachment",
    "relation": "enchanted_object",
    "required_card_type": "creature",
    "schema_version": 1
  },
  "destination": "library",
  "op": "move",
  "position": 3
});
        let s44 = parse_move_val_spec(6, &n44).expect("move");
        let rt = serde_json::to_value(&s44).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
        let n45 = json!({
  "event": "continuous",
  "fragment": {
    "kind": "enchant",
    "value": {
      "controller_relation": "any",
      "object_kind": "permanent",
      "schema_version": 1
    }
  },
  "handler_id": "ability.static.enchant.v1",
  "schema_version": 1
});
        let s45 = parse_ability_static_enchant_v1_45_spec(6, &n45).expect("ability.static.enchant.v1");
        let rt = serde_json::to_value(&s45).expect("serialize roundtrip");
        assert_eq!(rt.as_object().unwrap().len(), 4);
    }

}
