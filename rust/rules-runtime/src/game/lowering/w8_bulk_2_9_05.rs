//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` `findings`-bearing cards (excluding `p2_*` and `card_level_only`)
//! mined from `np_project_v6_wave7_final/results.jsonl` whose `oracle_id` starts
//! with hex `c` or `d`, joined against `corpus_enriched_jsonl`
//! (45/45 cards matched; see `w8_reports/w8t_19_bulk_2_9_05.json`).
//!
//! Covered families (45 distinct cards, 45 parsers):
//!  1. `damage_fixed_set` (`W8b01DamageFixedSetSpec`) -- c000811e-bde7-4840-a3bb-9714d5c977eb (Orcish Artillery)
//!  2. `place_player_counters` (`W8b02PlacePlayerCountersSpec`) -- c000d5c3-5b0c-4c5c-9919-76640da0a1e4 (Kratos, Stoic Father)
//!  3. `incubate` (`W8b03IncubateSpec`) -- c00a13cc-3c2b-473f-801c-3cfcca642ac0 (Gift of Compleation)
//!  4. `damage_fixed_set` (`W8b04DamageFixedSetSpec`) -- c00f082b-787f-4f96-8356-c10d35713bc4 (Coalhauler Swine)
//!  5. `prohibit_next_untap` (`W8b05ProhibitNextUntapSpec`) -- c010d833-1873-4132-b4ff-8d78b3d7c2d7 (Bontu's Last Reckoning)
//!  6. `counter_stack_target` (`W8b06CounterStackTargetSpec`) -- c01411e0-77b2-4e65-a369-5dbe13745769 (Kheru Spellsnatcher)
//!  7. `create_token` (`W8b07CreateTokenSpec`) -- c018f072-8f6d-4835-a717-ed4ecba70d97 (Oni-Cult Anvil)
//!  8. `draw_each_player` (`W8b08DrawEachPlayerSpec`) -- c01aeaa5-1d3b-4493-9575-30175dcd780d (Gleaming Splendor)
//!  9. `move_public_zone_set` (`W8b09MovePublicZoneSetSpec`) -- c01b221f-3993-43ab-8cde-b42fb344e2a7 (Sunderflock)
//! 10. `create_damage_prevention_shield` (`W8b10CreateDamagePreventionShieldSpec`) -- c01d6fde-1bd2-4412-932a-9bc97d4e5aef (Gatta and Luzzu)
//! 11. `offer_optional_effect` (`W8b11OfferOptionalEffectSpec`) -- c021c808-dc58-4386-8758-68b858badbd5 (Mirror-Sigil Sergeant)
//! 12. `ability_ir_static:front:n2` (`W8b12AbilityIrStaticFrontN2Spec`) -- c022b5df-1d85-44c0-94a1-d01b345b845b (Bureau Headmaster)
//! 13. `modify_stats_until_end_of_turn` (`W8b13ModifyStatsUntilEndOfTurnSpec`) -- c027a8ef-6cdd-4c14-9d4f-b21c63312874 (Kodama's Might)
//! 14. `return_permanent_targets_to_owner_hand` (`W8b14ReturnPermanentTargetsToOwneSpec`) -- c0280d66-699f-4139-828b-a0f79ae2d20d (Spider-Man 2099, Miguel O'Hara)
//! 15. `fixed_library_selection` (`W8b15FixedLibrarySelectionSpec`) -- c02c5547-b9c9-4b2d-9d12-e87bfba8f2d2 (Herald's Horn)
//! 16. `offer_optional_effect` (`W8b16OfferOptionalEffectSpec`) -- c02ed1b7-1f8d-4196-a9b6-65e1b5a763d7 (Mordant Dragon)
//! 17. `search` (`W8b17SearchSpec`) -- c02fdb2e-10bb-49fc-bce0-b31b6fad8e38 (Bitter Ordeal)
//! 18. `apply_source_characteristics_until_end_of_turn` (`W8b18ApplySourceCharacteristicsUnSpec`) -- c0307f8d-b39a-4180-8a45-ddc019ee39f6 (Gift of Tusks)
//! 19. `set_public_tap_state` (`W8b19SetPublicTapStateSpec`) -- c03d073e-ea59-4873-952a-bcf2730f1115 (Ahn-Crop Champion)
//! 20. `counter_stack_target` (`W8b20CounterStackTargetSpec`) -- c04d4fd4-e5aa-431d-824b-8bc94245f103 (Fugitive Droid)
//! 21. `counter_stack_target` (`W8b21CounterStackTargetSpec`) -- c04dd88f-fb7f-43be-b586-7fc5642073dc (Avoid Fate)
//! 22. `ability_ir_spell:front` (`W8b22AbilityIrSpellFrontSpec`) -- c05d5a51-8e39-4475-9743-1adc60283c5a (Souls of the Lost)
//! 23. `grant_keyword_until_end_of_turn` (`W8b23GrantKeywordUntilEndOfTurnSpec`) -- c0602911-7d44-4a7a-a04c-837036ed3b82 (Spontaneous Artist)
//! 24. `manifest_card` (`W8b24ManifestCardSpec`) -- c0604afb-eae2-41c8-b390-dbc0f7e025ed (Ethereal Ambush)
//! 25. `apply_if_public_condition` (`W8b25ApplyIfPublicConditionSpec`) -- c06c17c2-203c-4b4a-8564-f29bc41c9eb5 (Eject the Warp Core)
//! 26. `copy_until_end_of_turn` (`W8b26CopyUntilEndOfTurnSpec`) -- c06d1127-a269-453f-9c06-e9c424998eb7 (Nanogene Conversion)
//! 27. `apply_source_characteristics_until_end_of_turn` (`W8b27ApplySourceCharacteristicsUnSpec`) -- c071257a-63e7-48d0-a677-0b396a09b624 (Restless Prairie)
//! 28. `create_token` (`W8b28CreateTokenSpec`) -- c07340bb-04b6-4a80-9999-727b8ab3534d (Éomer of the Riddermark)
//! 29. `draw` (`W8b29DrawSpec`) -- c077f939-73a9-455f-8de5-385162121b94 (Voltaic Whip)
//! 30. `ability_ir_static:front:n1` (`W8b30AbilityIrStaticFrontN1Spec`) -- c0891157-f3dd-4866-866f-fd13e9be9633 (Arwen, Weaver of Hope)
//! 31. `offer_optional_effect` (`W8b31OfferOptionalEffectSpec`) -- c08ce0ec-e3fc-4fc3-a7b0-ce8e8fd079c0 (Diviner's Wand)
//! 32. `copy_stack_item` (`W8b32CopyStackItemSpec`) -- c09c424b-6aba-4190-9f55-f0307d746386 (Scientist Supreme of A.I.M.)
//! 33. `protection_from_player_until_next_turn` (`W8b33ProtectionFromPlayerUntilNexSpec`) -- c0a18a53-d520-4795-9b3b-0f93bcf35848 (Eon Frolicker)
//! 34. `ability_ir_ability:ab1` (`W8b34AbilityIrAbilityAb1Spec`) -- c0ad16d7-2550-47e0-8581-0e22b27cb0d0 (Darigaaz's Attendant)
//! 35. `ability_ir_ability:ab2` (`W8b35AbilityIrAbilityAb2Spec`) -- c0adbddc-b070-4c5f-afe0-0474c72a9251 (Gemstone Caverns)
//! 36. `place_player_counters` (`W8b36PlacePlayerCountersSpec`) -- c0b1fba1-4338-4671-934b-098689ad2085 (Fynn, the Fangbearer)
//! 37. `bounce` (`W8b37BounceSpec`) -- c0b7e989-8194-484c-93aa-a44df0764a77 (Ureni's Rebuff)
//! 38. `apply_if_public_condition` (`W8b38ApplyIfPublicConditionSpec`) -- c0cc881c-b63b-44dd-8157-67680c65fc3d (Chandra's Triumph)
//! 39. `search` (`W8b39SearchSpec`) -- c0cdc333-6c5a-401c-9810-220d2027f2fe (Kyoshi Island Plaza)
//! 40. `create_token` (`W8b40CreateTokenSpec`) -- c0ce54a1-14a1-45f3-91d0-c57b581afc63 (Skyline Despot)
//! 41. `ability_ir_ability:ab1` (`W8b41AbilityIrAbilityAb1Spec`) -- c0d20e66-deb6-4a20-a2c1-8a79514e3792 (Black Tom Cassidy)
//! 42. `prepare_graveyard_creature_aura` (`W8b42PrepareGraveyardCreatureAuraSpec`) -- c0d8fef4-65f4-4769-982d-b397d2b7e977 (Animate Dead)
//! 43. `apply_if_public_condition` (`W8b43ApplyIfPublicConditionSpec`) -- c0dda0d0-1fae-4777-ba86-9fe7990bf3a8 (Secrets of the Golden City)
//! 44. `destroy` (`W8b44DestroySpec`) -- c0ebc1df-51ea-413b-bb88-7666a53ad783 (Otherworldly Escort)
//! 45. `lose_life` (`W8b45LoseLifeSpec`) -- c111703f-e37a-4eaf-b6e1-708a448e61aa (Ragged Veins)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder stub macros, zero card-name dispatch,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! exact-key checks via local 2-arg `fn has_exact_keys`, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_05;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route each opcode above to its corresponding `parse_w8b_*_spec` parser.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_05_SCHEMA_VERSION: u16 = 6;

const K01_EXACT_KEYS: &[&str] = &["amount", "fixed_target_controller_damage", "op", "source"];
const W8B01DAMAGEFIXEDSETFIXEDTARGETCONTROLLERDAMAGE_KEYS: &[&str] = &["controller_amount", "schema_version", "target_amount"];
const K02_EXACT_KEYS: &[&str] = &["amount", "counter", "op", "source", "subjects"];
const K03_EXACT_KEYS: &[&str] = &["amount", "controller", "op", "repetitions", "schema_version", "source"];
const K04_EXACT_KEYS: &[&str] = &["amount", "groups", "op", "source"];
const W8B04DAMAGEFIXEDSETAMOUNT_KEYS: &[&str] = &["binding_id", "characteristic", "coefficient", "history_fact", "kind", "origin", "schema_version"];
const K05_EXACT_KEYS: &[&str] = &["op", "player", "schema_version", "scope"];
const K06_EXACT_KEYS: &[&str] = &["allow_land", "destination", "op", "source_turn_up_counter_exile", "stack"];
const K07_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const W8B07CREATETOKENCHARACTERISTICS_KEYS: &[&str] = &["colors", "literal_token_name_version", "power", "toughness", "type_line"];
const K08_EXACT_KEYS: &[&str] = &["count", "op", "players"];
const K09_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const W8B09MOVEPUBLICZONESETSET_KEYS: &[&str] = &["destination", "exclude_source", "origin", "query", "relation_axis", "schema_version", "seat_relation", "target_seat"];
const K10_EXACT_KEYS: &[&str] = &["aftermath", "duration", "mode", "op", "source", "subject"];
const K11_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K12_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const W8B12ABILITYIRSTATICFRONTN2RUNTIME_KEYS: &[&str] = &["coverage", "destination", "event_condition", "handlers", "notes", "provenance", "requires_arbiter", "semantic_schema_version", "tests", "trust_level", "version"];
const W8B12ABILITYIRSTATICFRONTN2SOURCESPAN_KEYS: &[&str] = &["end", "line", "start"];
const W8B12ABILITYIRSTATICFRONTN2TIMINGPERMISSIONS_KEYS: &[&str] = &["event"];
const W8B12ABILITYIRSTATICFRONTN2TRUSTCLOSURE_KEYS: &[&str] = &["blockers", "evidence_fingerprint", "fingerprint", "profile", "reachable", "registry_fingerprint", "requested", "trusted"];
const K13_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K14_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K15_EXACT_KEYS: &[&str] = &["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_reveal", "selection_policy"];
const K16_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K17_EXACT_KEYS: &[&str] = &["count", "destination", "library_player", "op", "optional", "reveal", "schema_version", "searching_player", "selector", "shuffle_after", "zone"];
const W8B17SEARCHCOUNT_KEYS: &[&str] = &["maximum", "minimum"];
const K18_EXACT_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const W8B18APPLYSOURCECHARACTERISTICSUNCHARACTERISTICS_KEYS: &[&str] = &["base_power", "base_toughness", "card_types", "colors", "creature_subtypes", "keywords", "remove_all_abilities", "retain_creature_subtypes", "retain_types", "schema_version"];
const K19_EXACT_KEYS: &[&str] = &["op", "set", "source", "tapped"];
const W8B19SETPUBLICTAPSTATESET_KEYS: &[&str] = &["controller_relation", "exclude_source", "query", "target_controller"];
const K20_EXACT_KEYS: &[&str] = &["op", "stack"];
const K21_EXACT_KEYS: &[&str] = &["op", "stack"];
const K22_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const W8B22ABILITYIRSPELLFRONTCOSTS_KEYS: &[&str] = &["additional_costs"];
const W8B22ABILITYIRSPELLFRONTRUNTIME_KEYS: &[&str] = &["coverage", "destination", "event_condition", "handlers", "notes", "provenance", "requires_arbiter", "semantic_schema_version", "tests", "trust_level", "version"];
const W8B22ABILITYIRSPELLFRONTSOURCESPAN_KEYS: &[&str] = &["end", "line", "start"];
const W8B22ABILITYIRSPELLFRONTTIMINGPERMISSIONS_KEYS: &[&str] = &["event"];
const W8B22ABILITYIRSPELLFRONTTRUSTCLOSURE_KEYS: &[&str] = &["blockers", "evidence_fingerprint", "fingerprint", "profile", "reachable", "registry_fingerprint", "requested", "trusted"];
const K23_EXACT_KEYS: &[&str] = &["card", "keyword", "op"];
const K24_EXACT_KEYS: &[&str] = &["mode", "op", "player"];
const K25_EXACT_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const W8B25APPLYIFPUBLICCONDITIONCONDITION_KEYS: &[&str] = &["kind", "schema_version"];
const K26_EXACT_KEYS: &[&str] = &["op", "scope", "target", "temporary_creature_copy_set_version"];
const K27_EXACT_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const W8B27APPLYSOURCECHARACTERISTICSUNCHARACTERISTICS_KEYS: &[&str] = &["base_power", "base_toughness", "card_types", "colors", "creature_subtypes", "keywords", "remove_all_abilities", "retain_creature_subtypes", "retain_types", "schema_version"];
const K28_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const W8B28CREATETOKENCHARACTERISTICS_KEYS: &[&str] = &["colors", "literal_token_name_version", "power", "toughness", "type_line"];
const K29_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K30_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const W8B30ABILITYIRSTATICFRONTN1RUNTIME_KEYS: &[&str] = &["coverage", "destination", "event_condition", "handlers", "notes", "provenance", "requires_arbiter", "semantic_schema_version", "tests", "trust_level", "version"];
const W8B30ABILITYIRSTATICFRONTN1SOURCESPAN_KEYS: &[&str] = &["end", "line", "start"];
const W8B30ABILITYIRSTATICFRONTN1TIMINGPERMISSIONS_KEYS: &[&str] = &["event"];
const W8B30ABILITYIRSTATICFRONTN1TRUSTCLOSURE_KEYS: &[&str] = &["blockers", "evidence_fingerprint", "fingerprint", "profile", "reachable", "registry_fingerprint", "requested", "trusted"];
const K31_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K32_EXACT_KEYS: &[&str] = &["op", "stack"];
const K33_EXACT_KEYS: &[&str] = &["from_player", "include_controlled_planeswalkers", "op", "player", "schema_version", "source"];
const K34_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const W8B34ABILITYIRABILITYAB1COSTS_KEYS: &[&str] = &["choices", "complex_symbols", "discard_source", "energy_payment", "exile_source", "life_payment", "loyalty_delta", "mana", "sacrifice_source", "source_counter_removal_cost", "tap_source", "text", "uncompiled_costs", "untap_source"];
const W8B34ABILITYIRABILITYAB1RUNTIME_KEYS: &[&str] = &["coverage", "destination", "event_condition", "handlers", "notes", "provenance", "requires_arbiter", "semantic_schema_version", "tests", "trust_level", "version"];
const W8B34ABILITYIRABILITYAB1SOURCESPAN_KEYS: &[&str] = &["end", "line", "start"];
const W8B34ABILITYIRABILITYAB1TIMINGPERMISSIONS_KEYS: &[&str] = &["event"];
const W8B34ABILITYIRABILITYAB1TRUSTCLOSURE_KEYS: &[&str] = &["blockers", "evidence_fingerprint", "fingerprint", "profile", "reachable", "registry_fingerprint", "requested", "trusted"];
const K35_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const W8B35ABILITYIRABILITYAB2COSTS_KEYS: &[&str] = &["choices", "complex_symbols", "discard_source", "energy_payment", "exile_source", "life_payment", "loyalty_delta", "mana", "sacrifice_source", "source_counter_removal_cost", "tap_source", "text", "uncompiled_costs", "untap_source"];
const W8B35ABILITYIRABILITYAB2RUNTIME_KEYS: &[&str] = &["coverage", "destination", "event_condition", "handlers", "notes", "provenance", "requires_arbiter", "semantic_schema_version", "tests", "trust_level", "version"];
const W8B35ABILITYIRABILITYAB2SOURCESPAN_KEYS: &[&str] = &["end", "line", "start"];
const W8B35ABILITYIRABILITYAB2TIMINGPERMISSIONS_KEYS: &[&str] = &["event"];
const W8B35ABILITYIRABILITYAB2TRUSTCLOSURE_KEYS: &[&str] = &["blockers", "evidence_fingerprint", "fingerprint", "profile", "reachable", "registry_fingerprint", "requested", "trusted"];
const K36_EXACT_KEYS: &[&str] = &["amount", "controlled_deathtouch_combat_poison_version", "counter", "op", "source", "subjects", "target"];
const K37_EXACT_KEYS: &[&str] = &["card", "op"];
const K38_EXACT_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version", "target_binding"];
const W8B38APPLYIFPUBLICCONDITIONCONDITION_KEYS: &[&str] = &["amount", "counter_name", "kind", "predicate", "quantity", "schema_version"];
const W8B38APPLYIFPUBLICCONDITIONTARGETBINDING_KEYS: &[&str] = &["categories", "controller_relation", "count", "types_any", "zones"];
const K39_EXACT_KEYS: &[&str] = &["bound", "count", "destination", "enters_tapped_override", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const W8B39SEARCHBOUND_KEYS: &[&str] = &["coefficient", "kind", "quantity", "schema_version"];
const W8B39SEARCHCOUNT_KEYS: &[&str] = &["maximum", "minimum"];
const W8B39SEARCHSELECTOR_KEYS: &[&str] = &["supertypes", "types"];
const K40_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const W8B40CREATETOKENCHARACTERISTICS_KEYS: &[&str] = &["colors", "keywords", "literal_token_name_version", "power", "toughness", "type_line"];
const K41_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const W8B41ABILITYIRABILITYAB1COSTS_KEYS: &[&str] = &["choices", "complex_symbols", "discard_source", "energy_payment", "exile_source", "life_payment", "loyalty_delta", "mana", "sacrifice_source", "source_counter_removal_cost", "tap_source", "text", "uncompiled_costs", "untap_source"];
const W8B41ABILITYIRABILITYAB1RUNTIME_KEYS: &[&str] = &["coverage", "destination", "event_condition", "handlers", "notes", "provenance", "requires_arbiter", "semantic_schema_version", "tests", "trust_level", "version"];
const W8B41ABILITYIRABILITYAB1SOURCESPAN_KEYS: &[&str] = &["end", "line", "start"];
const W8B41ABILITYIRABILITYAB1TIMINGPERMISSIONS_KEYS: &[&str] = &["event"];
const W8B41ABILITYIRABILITYAB1TRUSTCLOSURE_KEYS: &[&str] = &["blockers", "evidence_fingerprint", "fingerprint", "profile", "reachable", "registry_fingerprint", "requested", "trusted"];
const K42_EXACT_KEYS: &[&str] = &["aura", "card", "op"];
const K43_EXACT_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const W8B43APPLYIFPUBLICCONDITIONCONDITION_KEYS: &[&str] = &["amount", "counter_name", "kind", "schema_version"];
const K44_EXACT_KEYS: &[&str] = &["card", "op"];
const K45_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const W8B45LOSELIFEAMOUNT_KEYS: &[&str] = &["binding_id", "characteristic", "coefficient", "history_fact", "kind", "origin", "schema_version"];
const W8B45LOSELIFEPLAYER_KEYS: &[&str] = &["kind", "schema_version"];

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version >= MIN_W8_BULK_2_9_05_SCHEMA_VERSION {
        Ok(())
    } else {
        Err(LoweringError::native(format!(
            "{label} requires schema_version >= 6, got {schema_version}"
        )))
    }
}

fn has_exact_keys(obj: &Map<String, Value>, expected: &[&str]) -> bool {
    if obj.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| obj.contains_key(*key))
}

fn expect_object_exact<'a>(
    node: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label}: expected JSON object")))?;
    if !has_exact_keys(obj, expected) {
        return Err(LoweringError::native(format!(
            "{label}: unexpected or missing object keys"
        )));
    }
    Ok(obj)
}

fn parse_strict_struct<T: for<'de> Deserialize<'de>>(
    schema_version: u16,
    node: &Value,
    expected_keys: &[&str],
    label: &str,
) -> LoweringResult<T> {
    require_schema_v6(schema_version, label)?;
    let _ = expect_object_exact(node, expected_keys, label)?;
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("{label}: {err}")))
}

// ---------------------------------------------------------------------------
// Nested Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b01DamageFixedSetFixedTargetControllerDamage {
    pub controller_amount: i64,
    pub schema_version: i64,
    pub target_amount: i64,
}

impl W8b01DamageFixedSetFixedTargetControllerDamage {
    pub const EXACT_KEYS: &'static [&'static str] = W8B01DAMAGEFIXEDSETFIXEDTARGETCONTROLLERDAMAGE_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b04DamageFixedSetAmount {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

impl W8b04DamageFixedSetAmount {
    pub const EXACT_KEYS: &'static [&'static str] = W8B04DAMAGEFIXEDSETAMOUNT_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b07CreateTokenCharacteristics {
    pub colors: Vec<Value>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

impl W8b07CreateTokenCharacteristics {
    pub const EXACT_KEYS: &'static [&'static str] = W8B07CREATETOKENCHARACTERISTICS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b09MovePublicZoneSetSet {
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: Map<String, Value>,
    #[serde(rename = "relation_axis")]
    pub relation_axis: String,
    pub schema_version: i64,
    pub seat_relation: String,
    pub target_seat: Option<Value>,
}

impl W8b09MovePublicZoneSetSet {
    pub const EXACT_KEYS: &'static [&'static str] = W8B09MOVEPUBLICZONESETSET_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b12AbilityIrStaticFrontN2Runtime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Map<String, Value>,
    #[serde(rename = "requires_arbiter")]
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

impl W8b12AbilityIrStaticFrontN2Runtime {
    pub const EXACT_KEYS: &'static [&'static str] = W8B12ABILITYIRSTATICFRONTN2RUNTIME_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b12AbilityIrStaticFrontN2SourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

impl W8b12AbilityIrStaticFrontN2SourceSpan {
    pub const EXACT_KEYS: &'static [&'static str] = W8B12ABILITYIRSTATICFRONTN2SOURCESPAN_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b12AbilityIrStaticFrontN2TimingPermissions {
    pub event: String,
}

impl W8b12AbilityIrStaticFrontN2TimingPermissions {
    pub const EXACT_KEYS: &'static [&'static str] = W8B12ABILITYIRSTATICFRONTN2TIMINGPERMISSIONS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b12AbilityIrStaticFrontN2TrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    #[serde(rename = "reachable")]
    pub reachable: Vec<String>,
    #[serde(rename = "registry_fingerprint")]
    pub registry_fingerprint: String,
    #[serde(rename = "requested")]
    pub requested: Vec<String>,
    pub trusted: bool,
}

impl W8b12AbilityIrStaticFrontN2TrustClosure {
    pub const EXACT_KEYS: &'static [&'static str] = W8B12ABILITYIRSTATICFRONTN2TRUSTCLOSURE_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b17SearchCount {
    pub maximum: i64,
    pub minimum: i64,
}

impl W8b17SearchCount {
    pub const EXACT_KEYS: &'static [&'static str] = W8B17SEARCHCOUNT_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b18ApplySourceCharacteristicsUnCharacteristics {
    pub base_power: i64,
    pub base_toughness: i64,
    pub card_types: Vec<String>,
    pub colors: Vec<String>,
    pub creature_subtypes: Vec<String>,
    pub keywords: Vec<Value>,
    #[serde(rename = "remove_all_abilities")]
    pub remove_all_abilities: bool,
    #[serde(rename = "retain_creature_subtypes")]
    pub retain_creature_subtypes: bool,
    #[serde(rename = "retain_types")]
    pub retain_types: bool,
    pub schema_version: i64,
}

impl W8b18ApplySourceCharacteristicsUnCharacteristics {
    pub const EXACT_KEYS: &'static [&'static str] = W8B18APPLYSOURCECHARACTERISTICSUNCHARACTERISTICS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b19SetPublicTapStateSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: Map<String, Value>,
    pub target_controller: Option<Value>,
}

impl W8b19SetPublicTapStateSet {
    pub const EXACT_KEYS: &'static [&'static str] = W8B19SETPUBLICTAPSTATESET_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b22AbilityIrSpellFrontCosts {
    pub additional_costs: Vec<Value>,
}

impl W8b22AbilityIrSpellFrontCosts {
    pub const EXACT_KEYS: &'static [&'static str] = W8B22ABILITYIRSPELLFRONTCOSTS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b22AbilityIrSpellFrontRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Map<String, Value>,
    #[serde(rename = "requires_arbiter")]
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

impl W8b22AbilityIrSpellFrontRuntime {
    pub const EXACT_KEYS: &'static [&'static str] = W8B22ABILITYIRSPELLFRONTRUNTIME_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b22AbilityIrSpellFrontSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

impl W8b22AbilityIrSpellFrontSourceSpan {
    pub const EXACT_KEYS: &'static [&'static str] = W8B22ABILITYIRSPELLFRONTSOURCESPAN_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b22AbilityIrSpellFrontTimingPermissions {
    pub event: String,
}

impl W8b22AbilityIrSpellFrontTimingPermissions {
    pub const EXACT_KEYS: &'static [&'static str] = W8B22ABILITYIRSPELLFRONTTIMINGPERMISSIONS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b22AbilityIrSpellFrontTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    #[serde(rename = "reachable")]
    pub reachable: Vec<String>,
    #[serde(rename = "registry_fingerprint")]
    pub registry_fingerprint: String,
    #[serde(rename = "requested")]
    pub requested: Vec<String>,
    pub trusted: bool,
}

impl W8b22AbilityIrSpellFrontTrustClosure {
    pub const EXACT_KEYS: &'static [&'static str] = W8B22ABILITYIRSPELLFRONTTRUSTCLOSURE_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b25ApplyIfPublicConditionCondition {
    pub kind: String,
    pub schema_version: i64,
}

impl W8b25ApplyIfPublicConditionCondition {
    pub const EXACT_KEYS: &'static [&'static str] = W8B25APPLYIFPUBLICCONDITIONCONDITION_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b27ApplySourceCharacteristicsUnCharacteristics {
    pub base_power: i64,
    pub base_toughness: i64,
    pub card_types: Vec<String>,
    pub colors: Vec<String>,
    pub creature_subtypes: Vec<String>,
    pub keywords: Vec<Value>,
    #[serde(rename = "remove_all_abilities")]
    pub remove_all_abilities: bool,
    #[serde(rename = "retain_creature_subtypes")]
    pub retain_creature_subtypes: bool,
    #[serde(rename = "retain_types")]
    pub retain_types: bool,
    pub schema_version: i64,
}

impl W8b27ApplySourceCharacteristicsUnCharacteristics {
    pub const EXACT_KEYS: &'static [&'static str] = W8B27APPLYSOURCECHARACTERISTICSUNCHARACTERISTICS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b28CreateTokenCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

impl W8b28CreateTokenCharacteristics {
    pub const EXACT_KEYS: &'static [&'static str] = W8B28CREATETOKENCHARACTERISTICS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b30AbilityIrStaticFrontN1Runtime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Map<String, Value>,
    #[serde(rename = "requires_arbiter")]
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

impl W8b30AbilityIrStaticFrontN1Runtime {
    pub const EXACT_KEYS: &'static [&'static str] = W8B30ABILITYIRSTATICFRONTN1RUNTIME_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b30AbilityIrStaticFrontN1SourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

impl W8b30AbilityIrStaticFrontN1SourceSpan {
    pub const EXACT_KEYS: &'static [&'static str] = W8B30ABILITYIRSTATICFRONTN1SOURCESPAN_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b30AbilityIrStaticFrontN1TimingPermissions {
    pub event: String,
}

impl W8b30AbilityIrStaticFrontN1TimingPermissions {
    pub const EXACT_KEYS: &'static [&'static str] = W8B30ABILITYIRSTATICFRONTN1TIMINGPERMISSIONS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b30AbilityIrStaticFrontN1TrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    #[serde(rename = "reachable")]
    pub reachable: Vec<String>,
    #[serde(rename = "registry_fingerprint")]
    pub registry_fingerprint: String,
    #[serde(rename = "requested")]
    pub requested: Vec<String>,
    pub trusted: bool,
}

impl W8b30AbilityIrStaticFrontN1TrustClosure {
    pub const EXACT_KEYS: &'static [&'static str] = W8B30ABILITYIRSTATICFRONTN1TRUSTCLOSURE_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b34AbilityIrAbilityAb1Costs {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: Map<String, Value>,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

impl W8b34AbilityIrAbilityAb1Costs {
    pub const EXACT_KEYS: &'static [&'static str] = W8B34ABILITYIRABILITYAB1COSTS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b34AbilityIrAbilityAb1Runtime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Map<String, Value>,
    #[serde(rename = "requires_arbiter")]
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

impl W8b34AbilityIrAbilityAb1Runtime {
    pub const EXACT_KEYS: &'static [&'static str] = W8B34ABILITYIRABILITYAB1RUNTIME_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b34AbilityIrAbilityAb1SourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

impl W8b34AbilityIrAbilityAb1SourceSpan {
    pub const EXACT_KEYS: &'static [&'static str] = W8B34ABILITYIRABILITYAB1SOURCESPAN_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b34AbilityIrAbilityAb1TimingPermissions {
    pub event: String,
}

impl W8b34AbilityIrAbilityAb1TimingPermissions {
    pub const EXACT_KEYS: &'static [&'static str] = W8B34ABILITYIRABILITYAB1TIMINGPERMISSIONS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b34AbilityIrAbilityAb1TrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    #[serde(rename = "reachable")]
    pub reachable: Vec<String>,
    #[serde(rename = "registry_fingerprint")]
    pub registry_fingerprint: String,
    #[serde(rename = "requested")]
    pub requested: Vec<String>,
    pub trusted: bool,
}

impl W8b34AbilityIrAbilityAb1TrustClosure {
    pub const EXACT_KEYS: &'static [&'static str] = W8B34ABILITYIRABILITYAB1TRUSTCLOSURE_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b35AbilityIrAbilityAb2Costs {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: Map<String, Value>,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

impl W8b35AbilityIrAbilityAb2Costs {
    pub const EXACT_KEYS: &'static [&'static str] = W8B35ABILITYIRABILITYAB2COSTS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b35AbilityIrAbilityAb2Runtime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Map<String, Value>,
    #[serde(rename = "requires_arbiter")]
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

impl W8b35AbilityIrAbilityAb2Runtime {
    pub const EXACT_KEYS: &'static [&'static str] = W8B35ABILITYIRABILITYAB2RUNTIME_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b35AbilityIrAbilityAb2SourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

impl W8b35AbilityIrAbilityAb2SourceSpan {
    pub const EXACT_KEYS: &'static [&'static str] = W8B35ABILITYIRABILITYAB2SOURCESPAN_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b35AbilityIrAbilityAb2TimingPermissions {
    pub event: String,
}

impl W8b35AbilityIrAbilityAb2TimingPermissions {
    pub const EXACT_KEYS: &'static [&'static str] = W8B35ABILITYIRABILITYAB2TIMINGPERMISSIONS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b35AbilityIrAbilityAb2TrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    #[serde(rename = "reachable")]
    pub reachable: Vec<String>,
    #[serde(rename = "registry_fingerprint")]
    pub registry_fingerprint: String,
    #[serde(rename = "requested")]
    pub requested: Vec<String>,
    pub trusted: bool,
}

impl W8b35AbilityIrAbilityAb2TrustClosure {
    pub const EXACT_KEYS: &'static [&'static str] = W8B35ABILITYIRABILITYAB2TRUSTCLOSURE_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b38ApplyIfPublicConditionCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: Map<String, Value>,
    pub schema_version: i64,
}

impl W8b38ApplyIfPublicConditionCondition {
    pub const EXACT_KEYS: &'static [&'static str] = W8B38APPLYIFPUBLICCONDITIONCONDITION_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b38ApplyIfPublicConditionTargetBinding {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

impl W8b38ApplyIfPublicConditionTargetBinding {
    pub const EXACT_KEYS: &'static [&'static str] = W8B38APPLYIFPUBLICCONDITIONTARGETBINDING_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b39SearchBound {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: Map<String, Value>,
    pub schema_version: i64,
}

impl W8b39SearchBound {
    pub const EXACT_KEYS: &'static [&'static str] = W8B39SEARCHBOUND_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b39SearchCount {
    pub maximum: Option<Value>,
    pub minimum: i64,
}

impl W8b39SearchCount {
    pub const EXACT_KEYS: &'static [&'static str] = W8B39SEARCHCOUNT_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b39SearchSelector {
    pub supertypes: Vec<String>,
    pub types: Vec<String>,
}

impl W8b39SearchSelector {
    pub const EXACT_KEYS: &'static [&'static str] = W8B39SEARCHSELECTOR_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b40CreateTokenCharacteristics {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

impl W8b40CreateTokenCharacteristics {
    pub const EXACT_KEYS: &'static [&'static str] = W8B40CREATETOKENCHARACTERISTICS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b41AbilityIrAbilityAb1Costs {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: Map<String, Value>,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

impl W8b41AbilityIrAbilityAb1Costs {
    pub const EXACT_KEYS: &'static [&'static str] = W8B41ABILITYIRABILITYAB1COSTS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b41AbilityIrAbilityAb1Runtime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Map<String, Value>,
    #[serde(rename = "requires_arbiter")]
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

impl W8b41AbilityIrAbilityAb1Runtime {
    pub const EXACT_KEYS: &'static [&'static str] = W8B41ABILITYIRABILITYAB1RUNTIME_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b41AbilityIrAbilityAb1SourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

impl W8b41AbilityIrAbilityAb1SourceSpan {
    pub const EXACT_KEYS: &'static [&'static str] = W8B41ABILITYIRABILITYAB1SOURCESPAN_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b41AbilityIrAbilityAb1TimingPermissions {
    pub event: String,
}

impl W8b41AbilityIrAbilityAb1TimingPermissions {
    pub const EXACT_KEYS: &'static [&'static str] = W8B41ABILITYIRABILITYAB1TIMINGPERMISSIONS_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b41AbilityIrAbilityAb1TrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    #[serde(rename = "reachable")]
    pub reachable: Vec<String>,
    #[serde(rename = "registry_fingerprint")]
    pub registry_fingerprint: String,
    #[serde(rename = "requested")]
    pub requested: Vec<String>,
    pub trusted: bool,
}

impl W8b41AbilityIrAbilityAb1TrustClosure {
    pub const EXACT_KEYS: &'static [&'static str] = W8B41ABILITYIRABILITYAB1TRUSTCLOSURE_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b43ApplyIfPublicConditionCondition {
    pub amount: Option<Value>,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub schema_version: i64,
}

impl W8b43ApplyIfPublicConditionCondition {
    pub const EXACT_KEYS: &'static [&'static str] = W8B43APPLYIFPUBLICCONDITIONCONDITION_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b45LoseLifeAmount {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

impl W8b45LoseLifeAmount {
    pub const EXACT_KEYS: &'static [&'static str] = W8B45LOSELIFEAMOUNT_KEYS;
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b45LoseLifePlayer {
    pub kind: String,
    pub schema_version: i64,
}

impl W8b45LoseLifePlayer {
    pub const EXACT_KEYS: &'static [&'static str] = W8B45LOSELIFEPLAYER_KEYS;
}

// ---------------------------------------------------------------------------
// Top-Level Strict Typed Specs & Schema-v6 Parsers (45 Families)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b01DamageFixedSetSpec {
    pub amount: i64,
    pub fixed_target_controller_damage: W8b01DamageFixedSetFixedTargetControllerDamage,
    pub op: String,
    pub source: String,
}

pub fn parse_w8b_01_damage_fixed_set_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b01DamageFixedSetSpec> {
    parse_strict_struct(schema_version, node, K01_EXACT_KEYS, "damage_fixed_set")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b02PlacePlayerCountersSpec {
    pub amount: i64,
    pub counter: String,
    pub op: String,
    pub source: String,
    pub subjects: String,
}

pub fn parse_w8b_02_place_player_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b02PlacePlayerCountersSpec> {
    parse_strict_struct(schema_version, node, K02_EXACT_KEYS, "place_player_counters")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b03IncubateSpec {
    pub amount: i64,
    pub controller: String,
    pub op: String,
    #[serde(rename = "repetitions")]
    pub repetitions: i64,
    pub schema_version: i64,
    pub source: String,
}

pub fn parse_w8b_03_incubate_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b03IncubateSpec> {
    parse_strict_struct(schema_version, node, K03_EXACT_KEYS, "incubate")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b04DamageFixedSetSpec {
    pub amount: W8b04DamageFixedSetAmount,
    pub groups: Vec<Value>,
    pub op: String,
    pub source: String,
}

pub fn parse_w8b_04_damage_fixed_set_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b04DamageFixedSetSpec> {
    parse_strict_struct(schema_version, node, K04_EXACT_KEYS, "damage_fixed_set")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b05ProhibitNextUntapSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub scope: String,
}

pub fn parse_w8b_05_prohibit_next_untap_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b05ProhibitNextUntapSpec> {
    parse_strict_struct(schema_version, node, K05_EXACT_KEYS, "prohibit_next_untap")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b06CounterStackTargetSpec {
    pub allow_land: bool,
    pub destination: String,
    pub op: String,
    pub source_turn_up_counter_exile: i64,
    pub stack: String,
}

pub fn parse_w8b_06_counter_stack_target_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b06CounterStackTargetSpec> {
    parse_strict_struct(schema_version, node, K06_EXACT_KEYS, "counter_stack_target")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b07CreateTokenSpec {
    pub characteristics: W8b07CreateTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

pub fn parse_w8b_07_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b07CreateTokenSpec> {
    parse_strict_struct(schema_version, node, K07_EXACT_KEYS, "create_token")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b08DrawEachPlayerSpec {
    pub count: i64,
    pub op: String,
    pub players: String,
}

pub fn parse_w8b_08_draw_each_player_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b08DrawEachPlayerSpec> {
    parse_strict_struct(schema_version, node, K08_EXACT_KEYS, "draw_each_player")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b09MovePublicZoneSetSpec {
    pub op: String,
    pub set: W8b09MovePublicZoneSetSet,
    pub source: String,
}

pub fn parse_w8b_09_move_public_zone_set_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b09MovePublicZoneSetSpec> {
    parse_strict_struct(schema_version, node, K09_EXACT_KEYS, "move_public_zone_set")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b10CreateDamagePreventionShieldSpec {
    pub aftermath: Vec<Value>,
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub source: String,
    pub subject: String,
}

pub fn parse_w8b_10_create_damage_prevention_shield_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b10CreateDamagePreventionShieldSpec> {
    parse_strict_struct(schema_version, node, K10_EXACT_KEYS, "create_damage_prevention_shield")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b11OfferOptionalEffectSpec {
    pub effects: Vec<Value>,
    pub op: String,
    pub player: String,
}

pub fn parse_w8b_11_offer_optional_effect_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b11OfferOptionalEffectSpec> {
    parse_strict_struct(schema_version, node, K11_EXACT_KEYS, "offer_optional_effect")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b12AbilityIrStaticFrontN2Spec {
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
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    #[serde(rename = "replacement_effects")]
    pub replacement_effects: Vec<Value>,
    #[serde(rename = "residual_ids")]
    pub residual_ids: Vec<Value>,
    #[serde(rename = "runtime")]
    pub runtime: W8b12AbilityIrStaticFrontN2Runtime,
    pub semantic_key: String,
    pub source_span: W8b12AbilityIrStaticFrontN2SourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: W8b12AbilityIrStaticFrontN2TimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: W8b12AbilityIrStaticFrontN2TrustClosure,
    pub zone_permissions: Vec<Value>,
}

pub fn parse_w8b_12_ability_ir_static_front_n2_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b12AbilityIrStaticFrontN2Spec> {
    parse_strict_struct(schema_version, node, K12_EXACT_KEYS, "ability_ir_static:front:n2")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b13ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

pub fn parse_w8b_13_modify_stats_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b13ModifyStatsUntilEndOfTurnSpec> {
    parse_strict_struct(schema_version, node, K13_EXACT_KEYS, "modify_stats_until_end_of_turn")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b14ReturnPermanentTargetsToOwneSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

pub fn parse_w8b_14_return_permanent_targets_to_owne_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b14ReturnPermanentTargetsToOwneSpec> {
    parse_strict_struct(schema_version, node, K14_EXACT_KEYS, "return_permanent_targets_to_owner_hand")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b15FixedLibrarySelectionSpec {
    pub look_count: i64,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub public_reveal: bool,
    #[serde(rename = "remainder_destination")]
    pub remainder_destination: String,
    #[serde(rename = "remainder_order")]
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

pub fn parse_w8b_15_fixed_library_selection_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b15FixedLibrarySelectionSpec> {
    parse_strict_struct(schema_version, node, K15_EXACT_KEYS, "fixed_library_selection")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b16OfferOptionalEffectSpec {
    pub effects: Vec<Value>,
    pub op: String,
    pub player: String,
}

pub fn parse_w8b_16_offer_optional_effect_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b16OfferOptionalEffectSpec> {
    parse_strict_struct(schema_version, node, K16_EXACT_KEYS, "offer_optional_effect")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b17SearchSpec {
    pub count: W8b17SearchCount,
    pub destination: String,
    pub library_player: String,
    pub op: String,
    pub optional: bool,
    #[serde(rename = "reveal")]
    pub reveal: bool,
    pub schema_version: i64,
    pub searching_player: String,
    pub selector: Map<String, Value>,
    pub shuffle_after: bool,
    pub zone: String,
}

pub fn parse_w8b_17_search_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b17SearchSpec> {
    parse_strict_struct(schema_version, node, K17_EXACT_KEYS, "search")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b18ApplySourceCharacteristicsUnSpec {
    pub card: String,
    pub characteristics: W8b18ApplySourceCharacteristicsUnCharacteristics,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_w8b_18_apply_source_characteristics_unt_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b18ApplySourceCharacteristicsUnSpec> {
    parse_strict_struct(schema_version, node, K18_EXACT_KEYS, "apply_source_characteristics_until_end_of_turn")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b19SetPublicTapStateSpec {
    pub op: String,
    pub set: W8b19SetPublicTapStateSet,
    pub source: String,
    pub tapped: bool,
}

pub fn parse_w8b_19_set_public_tap_state_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b19SetPublicTapStateSpec> {
    parse_strict_struct(schema_version, node, K19_EXACT_KEYS, "set_public_tap_state")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b20CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

pub fn parse_w8b_20_counter_stack_target_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b20CounterStackTargetSpec> {
    parse_strict_struct(schema_version, node, K20_EXACT_KEYS, "counter_stack_target")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b21CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

pub fn parse_w8b_21_counter_stack_target_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b21CounterStackTargetSpec> {
    parse_strict_struct(schema_version, node, K21_EXACT_KEYS, "counter_stack_target")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b22AbilityIrSpellFrontSpec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: W8b22AbilityIrSpellFrontCosts,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    #[serde(rename = "replacement_effects")]
    pub replacement_effects: Vec<Value>,
    #[serde(rename = "residual_ids")]
    pub residual_ids: Vec<Value>,
    #[serde(rename = "runtime")]
    pub runtime: W8b22AbilityIrSpellFrontRuntime,
    pub semantic_key: String,
    pub source_span: W8b22AbilityIrSpellFrontSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: W8b22AbilityIrSpellFrontTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: W8b22AbilityIrSpellFrontTrustClosure,
    pub zone_permissions: Vec<Value>,
}

pub fn parse_w8b_22_ability_ir_spell_front_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b22AbilityIrSpellFrontSpec> {
    parse_strict_struct(schema_version, node, K22_EXACT_KEYS, "ability_ir_spell:front")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b23GrantKeywordUntilEndOfTurnSpec {
    pub card: String,
    pub keyword: String,
    pub op: String,
}

pub fn parse_w8b_23_grant_keyword_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b23GrantKeywordUntilEndOfTurnSpec> {
    parse_strict_struct(schema_version, node, K23_EXACT_KEYS, "grant_keyword_until_end_of_turn")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b24ManifestCardSpec {
    pub mode: String,
    pub op: String,
    pub player: String,
}

pub fn parse_w8b_24_manifest_card_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b24ManifestCardSpec> {
    parse_strict_struct(schema_version, node, K24_EXACT_KEYS, "manifest_card")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b25ApplyIfPublicConditionSpec {
    pub cast_fact: String,
    pub condition: W8b25ApplyIfPublicConditionCondition,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<Value>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
}

pub fn parse_w8b_25_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b25ApplyIfPublicConditionSpec> {
    parse_strict_struct(schema_version, node, K25_EXACT_KEYS, "apply_if_public_condition")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b26CopyUntilEndOfTurnSpec {
    pub op: String,
    pub scope: String,
    pub target: String,
    pub temporary_creature_copy_set_version: i64,
}

pub fn parse_w8b_26_copy_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b26CopyUntilEndOfTurnSpec> {
    parse_strict_struct(schema_version, node, K26_EXACT_KEYS, "copy_until_end_of_turn")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b27ApplySourceCharacteristicsUnSpec {
    pub card: String,
    pub characteristics: W8b27ApplySourceCharacteristicsUnCharacteristics,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_w8b_27_apply_source_characteristics_unt_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b27ApplySourceCharacteristicsUnSpec> {
    parse_strict_struct(schema_version, node, K27_EXACT_KEYS, "apply_source_characteristics_until_end_of_turn")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b28CreateTokenSpec {
    pub characteristics: W8b28CreateTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

pub fn parse_w8b_28_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b28CreateTokenSpec> {
    parse_strict_struct(schema_version, node, K28_EXACT_KEYS, "create_token")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b29DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

pub fn parse_w8b_29_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b29DrawSpec> {
    parse_strict_struct(schema_version, node, K29_EXACT_KEYS, "draw")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b30AbilityIrStaticFrontN1Spec {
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
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    #[serde(rename = "replacement_effects")]
    pub replacement_effects: Vec<Value>,
    #[serde(rename = "residual_ids")]
    pub residual_ids: Vec<Value>,
    #[serde(rename = "runtime")]
    pub runtime: W8b30AbilityIrStaticFrontN1Runtime,
    pub semantic_key: String,
    pub source_span: W8b30AbilityIrStaticFrontN1SourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: W8b30AbilityIrStaticFrontN1TimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: W8b30AbilityIrStaticFrontN1TrustClosure,
    pub zone_permissions: Vec<Value>,
}

pub fn parse_w8b_30_ability_ir_static_front_n1_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b30AbilityIrStaticFrontN1Spec> {
    parse_strict_struct(schema_version, node, K30_EXACT_KEYS, "ability_ir_static:front:n1")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b31OfferOptionalEffectSpec {
    pub effects: Vec<Value>,
    pub op: String,
    pub player: String,
}

pub fn parse_w8b_31_offer_optional_effect_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b31OfferOptionalEffectSpec> {
    parse_strict_struct(schema_version, node, K31_EXACT_KEYS, "offer_optional_effect")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b32CopyStackItemSpec {
    pub op: String,
    pub stack: String,
}

pub fn parse_w8b_32_copy_stack_item_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b32CopyStackItemSpec> {
    parse_strict_struct(schema_version, node, K32_EXACT_KEYS, "copy_stack_item")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b33ProtectionFromPlayerUntilNexSpec {
    pub from_player: String,
    pub include_controlled_planeswalkers: bool,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

pub fn parse_w8b_33_protection_from_player_until_nex_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b33ProtectionFromPlayerUntilNexSpec> {
    parse_strict_struct(schema_version, node, K33_EXACT_KEYS, "protection_from_player_until_next_turn")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b34AbilityIrAbilityAb1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: W8b34AbilityIrAbilityAb1Costs,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    #[serde(rename = "replacement_effects")]
    pub replacement_effects: Vec<Value>,
    #[serde(rename = "residual_ids")]
    pub residual_ids: Vec<Value>,
    #[serde(rename = "runtime")]
    pub runtime: W8b34AbilityIrAbilityAb1Runtime,
    pub semantic_key: String,
    pub source_span: W8b34AbilityIrAbilityAb1SourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: W8b34AbilityIrAbilityAb1TimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: W8b34AbilityIrAbilityAb1TrustClosure,
    pub zone_permissions: Vec<Value>,
}

pub fn parse_w8b_34_ability_ir_ability_ab1_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b34AbilityIrAbilityAb1Spec> {
    parse_strict_struct(schema_version, node, K34_EXACT_KEYS, "ability_ir_ability:ab1")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b35AbilityIrAbilityAb2Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: W8b35AbilityIrAbilityAb2Costs,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    #[serde(rename = "replacement_effects")]
    pub replacement_effects: Vec<Value>,
    #[serde(rename = "residual_ids")]
    pub residual_ids: Vec<Value>,
    #[serde(rename = "runtime")]
    pub runtime: W8b35AbilityIrAbilityAb2Runtime,
    pub semantic_key: String,
    pub source_span: W8b35AbilityIrAbilityAb2SourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: W8b35AbilityIrAbilityAb2TimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: W8b35AbilityIrAbilityAb2TrustClosure,
    pub zone_permissions: Vec<Value>,
}

pub fn parse_w8b_35_ability_ir_ability_ab2_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b35AbilityIrAbilityAb2Spec> {
    parse_strict_struct(schema_version, node, K35_EXACT_KEYS, "ability_ir_ability:ab2")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b36PlacePlayerCountersSpec {
    pub amount: i64,
    pub controlled_deathtouch_combat_poison_version: i64,
    pub counter: String,
    pub op: String,
    pub source: String,
    pub subjects: String,
    pub target: String,
}

pub fn parse_w8b_36_place_player_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b36PlacePlayerCountersSpec> {
    parse_strict_struct(schema_version, node, K36_EXACT_KEYS, "place_player_counters")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b37BounceSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_w8b_37_bounce_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b37BounceSpec> {
    parse_strict_struct(schema_version, node, K37_EXACT_KEYS, "bounce")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b38ApplyIfPublicConditionSpec {
    pub condition: W8b38ApplyIfPublicConditionCondition,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<Value>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
    pub target_binding: W8b38ApplyIfPublicConditionTargetBinding,
}

pub fn parse_w8b_38_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b38ApplyIfPublicConditionSpec> {
    parse_strict_struct(schema_version, node, K38_EXACT_KEYS, "apply_if_public_condition")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b39SearchSpec {
    pub bound: W8b39SearchBound,
    pub count: W8b39SearchCount,
    pub destination: String,
    pub enters_tapped_override: bool,
    pub op: String,
    #[serde(rename = "reveal")]
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: W8b39SearchSelector,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

pub fn parse_w8b_39_search_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b39SearchSpec> {
    parse_strict_struct(schema_version, node, K39_EXACT_KEYS, "search")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b40CreateTokenSpec {
    pub characteristics: W8b40CreateTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

pub fn parse_w8b_40_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b40CreateTokenSpec> {
    parse_strict_struct(schema_version, node, K40_EXACT_KEYS, "create_token")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b41AbilityIrAbilityAb1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: W8b41AbilityIrAbilityAb1Costs,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    #[serde(rename = "replacement_effects")]
    pub replacement_effects: Vec<Value>,
    #[serde(rename = "residual_ids")]
    pub residual_ids: Vec<Value>,
    #[serde(rename = "runtime")]
    pub runtime: W8b41AbilityIrAbilityAb1Runtime,
    pub semantic_key: String,
    pub source_span: W8b41AbilityIrAbilityAb1SourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: W8b41AbilityIrAbilityAb1TimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: W8b41AbilityIrAbilityAb1TrustClosure,
    pub zone_permissions: Vec<Value>,
}

pub fn parse_w8b_41_ability_ir_ability_ab1_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b41AbilityIrAbilityAb1Spec> {
    parse_strict_struct(schema_version, node, K41_EXACT_KEYS, "ability_ir_ability:ab1")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b42PrepareGraveyardCreatureAuraSpec {
    pub aura: String,
    pub card: String,
    pub op: String,
}

pub fn parse_w8b_42_prepare_graveyard_creature_aura_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b42PrepareGraveyardCreatureAuraSpec> {
    parse_strict_struct(schema_version, node, K42_EXACT_KEYS, "prepare_graveyard_creature_aura")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b43ApplyIfPublicConditionSpec {
    pub condition: W8b43ApplyIfPublicConditionCondition,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<Value>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
}

pub fn parse_w8b_43_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b43ApplyIfPublicConditionSpec> {
    parse_strict_struct(schema_version, node, K43_EXACT_KEYS, "apply_if_public_condition")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b44DestroySpec {
    pub card: String,
    pub op: String,
}

pub fn parse_w8b_44_destroy_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b44DestroySpec> {
    parse_strict_struct(schema_version, node, K44_EXACT_KEYS, "destroy")
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8b45LoseLifeSpec {
    pub amount: W8b45LoseLifeAmount,
    pub op: String,
    pub player: W8b45LoseLifePlayer,
}

pub fn parse_w8b_45_lose_life_spec(schema_version: u16, node: &Value) -> LoweringResult<W8b45LoseLifeSpec> {
    parse_strict_struct(schema_version, node, K45_EXACT_KEYS, "lose_life")
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 families + gating + strictness)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_group_01_to_06() {
        let n01: Value = serde_json::from_str("{\"amount\": 5, \"fixed_target_controller_damage\": {\"controller_amount\": 3, \"schema_version\": 1, \"target_amount\": 2}, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}").expect("json_1");
        let s01 = parse_w8b_01_damage_fixed_set_spec(6, &n01).expect("damage_fixed_set_01");
        let back01 = serde_json::to_value(&s01).expect("ser_1");
        assert!(back01.is_object());
        let n02: Value = serde_json::from_str("{\"amount\": 1, \"counter\": \"experience\", \"op\": \"place_player_counters\", \"source\": \"$source\", \"subjects\": \"controller\"}").expect("json_2");
        let s02 = parse_w8b_02_place_player_counters_spec(6, &n02).expect("place_player_counters_02");
        let back02 = serde_json::to_value(&s02).expect("ser_2");
        assert!(back02.is_object());
        let n03: Value = serde_json::from_str("{\"amount\": 3, \"controller\": \"$controller\", \"op\": \"incubate\", \"repetitions\": 1, \"schema_version\": 1, \"source\": \"$source\"}").expect("json_3");
        let s03 = parse_w8b_03_incubate_spec(6, &n03).expect("incubate_03");
        let back03 = serde_json::to_value(&s03).expect("ser_3");
        assert!(back03.is_object());
        let n04: Value = serde_json::from_str("{\"amount\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_event_amount\", \"schema_version\": 1}, \"groups\": [{\"kind\": \"players\", \"relation\": \"all\"}], \"op\": \"damage_fixed_set\", \"source\": \"$source\"}").expect("json_4");
        let s04 = parse_w8b_04_damage_fixed_set_spec(6, &n04).expect("damage_fixed_set_04");
        let back04 = serde_json::to_value(&s04).expect("ser_4");
        assert!(back04.is_object());
        let n05: Value = serde_json::from_str("{\"op\": \"prohibit_next_untap\", \"player\": \"$controller\", \"schema_version\": 2, \"scope\": \"lands\"}").expect("json_5");
        let s05 = parse_w8b_05_prohibit_next_untap_spec(6, &n05).expect("prohibit_next_untap_05");
        let back05 = serde_json::to_value(&s05).expect("ser_5");
        assert!(back05.is_object());
        let n06: Value = serde_json::from_str("{\"allow_land\": false, \"destination\": \"exile\", \"op\": \"counter_stack_target\", \"source_turn_up_counter_exile\": 1, \"stack\": \"$target.0\"}").expect("json_6");
        let s06 = parse_w8b_06_counter_stack_target_spec(6, &n06).expect("counter_stack_target_06");
        let back06 = serde_json::to_value(&s06).expect("ser_6");
        assert!(back06.is_object());
    }

    #[test]
    fn parses_group_07_to_12() {
        let n07: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Artifact Creature — Construct\"}, \"controller\": \"$controller\", \"name\": \"Construct Token\", \"op\": \"create_token\", \"quantity\": 1}").expect("json_7");
        let s07 = parse_w8b_07_create_token_spec(6, &n07).expect("create_token_07");
        let back07 = serde_json::to_value(&s07).expect("ser_7");
        assert!(back07.is_object());
        let n08: Value = serde_json::from_str("{\"count\": 1, \"op\": \"draw_each_player\", \"players\": \"$target_group.target_0\"}").expect("json_8");
        let s08 = parse_w8b_08_draw_each_player_spec(6, &n08).expect("draw_each_player_08");
        let back08 = serde_json::to_value(&s08).expect("ser_8");
        assert!(back08.is_object());
        let n09: Value = serde_json::from_str("{\"op\": \"move_public_zone_set\", \"set\": {\"destination\": \"hand\", \"exclude_source\": false, \"origin\": \"battlefield\", \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [\"elemental\"], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"relation_axis\": \"controller\", \"schema_version\": 1, \"seat_relation\": \"any\", \"target_seat\": null}, \"source\": \"$source\"}").expect("json_9");
        let s09 = parse_w8b_09_move_public_zone_set_spec(6, &n09).expect("move_public_zone_set_09");
        let back09 = serde_json::to_value(&s09).expect("ser_9");
        assert!(back09.is_object());
        let n10: Value = serde_json::from_str("{\"aftermath\": [{\"counter_name\": \"+1/+1\", \"fixed_amount\": 0, \"kind\": \"place_counters\", \"per_prevented\": 1, \"placing_player\": \"$controller\", \"schema_version\": 2, \"subject\": \"$target.0\"}], \"duration\": \"until_end_of_turn\", \"mode\": \"all\", \"op\": \"create_damage_prevention_shield\", \"source\": \"$source\", \"subject\": \"$target.0\"}").expect("json_10");
        let s10 = parse_w8b_10_create_damage_prevention_shield_spec(6, &n10).expect("create_damage_prevention_shield_10");
        let back10 = serde_json::to_value(&s10).expect("ser_10");
        assert!(back10.is_object());
        let n11: Value = serde_json::from_str("{\"effects\": [{\"controller\": \"$controller\", \"copy_spec\": {\"cleanup\": \"none\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [], \"colors\": null, \"creature_subtypes\": null, \"power\": null, \"remove_legendary\": false, \"schema_version\": 1, \"toughness\": null}, \"keyword_duration\": \"zone_object\", \"origin\": \"source\", \"schema_version\": 1, \"temporary_keywords\": []}, \"op\": \"create_token\", \"quantity\": 1}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}").expect("json_11");
        let s11 = parse_w8b_11_offer_optional_effect_spec(6, &n11).expect("offer_optional_effect_11");
        let back11 = serde_json::to_value(&s11).expect("ser_11");
        assert!(back11.is_object());
        let n12: Value = serde_json::from_str("{\"ability_id\": \"static:front:n2\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"activation.mana_cost.static_generic\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Bureau Headmaster — Equip abilities you activate cost {1} less to activate.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"runtime_static_handler\", \"current_ability_fragment_required\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"event\": \"activation.mana_cost.modify\", \"handler_id\": \"modification.activation-cost.fixed-generic.v1\", \"modifier\": {\"ability_scope\": \"equip\", \"controller_relation\": \"source_controller\", \"generic_adjustment\": -1, \"minimum_mana\": 0, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": []}, \"schema_version\": 1, \"subject_relation\": \"any\"}, \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"4004f4c9daefa7c1daa04dd092f1ac50b3f5b4f47a05d0fd4b1ffffa73b0b0d7\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"1c1d0142fcc3c3575bb2ed8b25b3cbdf4c91b721f61c9ea9647b1b25c0da8700\", \"source_oracle_hash\": \"1ba3bb5bdd75125f6ee7d4f28bc92ff5b28eaacc817f697bd7f9abfcb21d9588\", \"source_rulings_hash\": \"dfbbcca58b990d5b70a41b91b372bc1259b6436d4f1f9ead0deef341ac722e9e\", \"source_span\": {\"end\": 104, \"line\": 2, \"start\": 49}, \"template_id\": \"fixed-public-activation-cost-modifier-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-public-activation-cost-modifier-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c022b5df-1d85-44c0-94a1-d01b345b845b:static:front:n2\", \"source_span\": {\"end\": 104, \"line\": 2, \"start\": 49}, \"static_effects\": [{\"effect_nodes\": []}], \"targets\": null, \"timing_permissions\": {\"event\": \"activation.mana_cost.modify\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"4004f4c9daefa7c1daa04dd092f1ac50b3f5b4f47a05d0fd4b1ffffa73b0b0d7\", \"profile\": \"commander_review\", \"reachable\": [\"activation.mana_cost.static_generic\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"activation.mana_cost.static_generic\"], \"trusted\": true}, \"zone_permissions\": []}").expect("json_12");
        let s12 = parse_w8b_12_ability_ir_static_front_n2_spec(6, &n12).expect("ability_ir_static_front_n2_12");
        let back12 = serde_json::to_value(&s12).expect("ser_12");
        assert!(back12.is_object());
    }

    #[test]
    fn parses_group_13_to_18() {
        let n13: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": 2, \"toughness\": 2}").expect("json_13");
        let s13 = parse_w8b_13_modify_stats_until_end_of_turn_spec(6, &n13).expect("modify_stats_until_end_of_turn_13");
        let back13 = serde_json::to_value(&s13).expect("ser_13");
        assert!(back13.is_object());
        let n14: Value = serde_json::from_str("{\"cards\": \"$targets\", \"maximum_targets\": 1, \"op\": \"return_permanent_targets_to_owner_hand\"}").expect("json_14");
        let s14 = parse_w8b_14_return_permanent_targets_to_owne_spec(6, &n14).expect("return_permanent_targets_to_owner_hand_14");
        let back14 = serde_json::to_value(&s14).expect("ser_14");
        assert!(back14.is_object());
        let n15: Value = serde_json::from_str("{\"look_count\": 1, \"maximum\": 1, \"minimum\": 0, \"op\": \"fixed_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [[{\"creatures_only\": true, \"designation\": \"creature_type\", \"kind\": \"source_entry_designation_library_filter\", \"schema_version\": 2}]], \"public_reveal\": false, \"remainder_destination\": \"keep_top\", \"remainder_order\": \"chosen\", \"schema_version\": 6, \"selected_reveal\": true, \"selection_policy\": \"up_to_matching\"}").expect("json_15");
        let s15 = parse_w8b_15_fixed_library_selection_spec(6, &n15).expect("fixed_library_selection_15");
        let back15 = serde_json::to_value(&s15).expect("ser_15");
        assert!(back15.is_object());
        let n16: Value = serde_json::from_str("{\"effects\": [{\"amount\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_event_amount\", \"schema_version\": 1}, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}").expect("json_16");
        let s16 = parse_w8b_16_offer_optional_effect_spec(6, &n16).expect("offer_optional_effect_16");
        let back16 = serde_json::to_value(&s16).expect("ser_16");
        assert!(back16.is_object());
        let n17: Value = serde_json::from_str("{\"count\": {\"maximum\": 1, \"minimum\": 1}, \"destination\": \"exile\", \"library_player\": \"$target.0\", \"op\": \"search\", \"optional\": false, \"reveal\": false, \"schema_version\": 9, \"searching_player\": \"$controller\", \"selector\": {}, \"shuffle_after\": true, \"zone\": \"library\"}").expect("json_17");
        let s17 = parse_w8b_17_search_spec(6, &n17).expect("search_17");
        let back17 = serde_json::to_value(&s17).expect("ser_17");
        assert!(back17.is_object());
        let n18: Value = serde_json::from_str("{\"card\": \"$target.0\", \"characteristics\": {\"base_power\": 3, \"base_toughness\": 3, \"card_types\": [\"Creature\"], \"colors\": [\"G\"], \"creature_subtypes\": [\"Elephant\"], \"keywords\": [], \"remove_all_abilities\": true, \"retain_creature_subtypes\": false, \"retain_types\": false, \"schema_version\": 2}, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 2}").expect("json_18");
        let s18 = parse_w8b_18_apply_source_characteristics_unt_spec(6, &n18).expect("apply_source_characteristics_until_end_of_turn_18");
        let back18 = serde_json::to_value(&s18).expect("ser_18");
        assert!(back18.is_object());
    }

    #[test]
    fn parses_group_19_to_24() {
        let n19: Value = serde_json::from_str("{\"op\": \"set_public_tap_state\", \"set\": {\"controller_relation\": \"actor\", \"exclude_source\": true, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\", \"tapped\": false}").expect("json_19");
        let s19 = parse_w8b_19_set_public_tap_state_spec(6, &n19).expect("set_public_tap_state_19");
        let back19 = serde_json::to_value(&s19).expect("ser_19");
        assert!(back19.is_object());
        let n20: Value = serde_json::from_str("{\"op\": \"counter_stack_target\", \"stack\": \"$target.0\"}").expect("json_20");
        let s20 = parse_w8b_20_counter_stack_target_spec(6, &n20).expect("counter_stack_target_20");
        let back20 = serde_json::to_value(&s20).expect("ser_20");
        assert!(back20.is_object());
        let n21: Value = serde_json::from_str("{\"op\": \"counter_stack_target\", \"stack\": \"$target.0\"}").expect("json_21");
        let s21 = parse_w8b_21_counter_stack_target_spec(6, &n21).expect("counter_stack_target_21");
        let back21 = serde_json::to_value(&s21).expect("ser_21");
        assert!(back21.is_object());
        let n22: Value = serde_json::from_str("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.fixed_sacrifice\", \"casting.additional_cost.zone_change.fixed_discard\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"additional_costs\": [{\"kind\": \"alternative_additional_cost\", \"options\": [{\"choice_field\": \"discard_cards\", \"count\": 1, \"kind\": \"zone_change\", \"operation\": \"discard_one\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": \"$actor\", \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"schema_version\": 1}, {\"choice_field\": \"sacrifice_cards\", \"count\": 1, \"kind\": \"zone_change\", \"operation\": \"sacrifice_one\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1}], \"schema_version\": 1}]}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Souls of the Lost\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-permanent-additional-cost-declaration\", \"cr-601-casting-spells\"], \"destination\": \"battlefield\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"aab46a8fbd20a6d97887de847abecf817d1ec128ac5268c5e71d4c80dd1ee332\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"card_program_admission\": {\"material_residual_count\": 0, \"oracle_ir_status\": \"exact\", \"schema_version\": 1}, \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"d1a05b03ddd67a43a00ded2693e02d9a6ca47b3d63db64afc2554d9903cbddba\", \"source_oracle_hash\": \"7decc939eb2c1516d13025573cc8176595bdf6e9e5e805f6c207c3bd44f114e2\", \"source_rulings_hash\": \"5e637785ae1f18d33fc1d8c9f91871aa2b5936a95a27578f5fc4d2dea6265cf9\", \"source_span\": {\"end\": 82, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-permanent-additional-cost-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-permanent-additional-cost-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c05d5a51-8e39-4475-9743-1adc60283c5a:spell:front\", \"source_span\": {\"end\": 82, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"aab46a8fbd20a6d97887de847abecf817d1ec128ac5268c5e71d4c80dd1ee332\", \"profile\": \"commander_review\", \"reachable\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.fixed_sacrifice\", \"casting.additional_cost.zone_change.fixed_discard\", \"trigger.event.normalized_zone_change\", \"zone.change.destination_replacement\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.fixed_sacrifice\", \"casting.additional_cost.zone_change.fixed_discard\"], \"trusted\": true}, \"zone_permissions\": []}").expect("json_22");
        let s22 = parse_w8b_22_ability_ir_spell_front_spec(6, &n22).expect("ability_ir_spell_front_22");
        let back22 = serde_json::to_value(&s22).expect("ser_22");
        assert!(back22.is_object());
        let n23: Value = serde_json::from_str("{\"card\": \"$target.0\", \"keyword\": \"Haste\", \"op\": \"grant_keyword_until_end_of_turn\"}").expect("json_23");
        let s23 = parse_w8b_23_grant_keyword_until_end_of_turn_spec(6, &n23).expect("grant_keyword_until_end_of_turn_23");
        let back23 = serde_json::to_value(&s23).expect("ser_23");
        assert!(back23.is_object());
        let n24: Value = serde_json::from_str("{\"mode\": \"top_two\", \"op\": \"manifest_card\", \"player\": \"$controller\"}").expect("json_24");
        let s24 = parse_w8b_24_manifest_card_spec(6, &n24).expect("manifest_card_24");
        let back24 = serde_json::to_value(&s24).expect("ser_24");
        assert!(back24.is_object());
    }

    #[test]
    fn parses_group_25_to_30() {
        let n25: Value = serde_json::from_str("{\"cast_fact\": \"$context.kicked\", \"condition\": {\"kind\": \"kicked_cast\", \"schema_version\": 1}, \"effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -6, \"toughness\": -6}], \"mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -2, \"toughness\": -2}], \"otherwise_mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 5}").expect("json_25");
        let s25 = parse_w8b_25_apply_if_public_condition_spec(6, &n25).expect("apply_if_public_condition_25");
        let back25 = serde_json::to_value(&s25).expect("ser_25");
        assert!(back25.is_object());
        let n26: Value = serde_json::from_str("{\"op\": \"copy_until_end_of_turn\", \"scope\": \"all_other_creatures_nonlegendary\", \"target\": \"$target.0\", \"temporary_creature_copy_set_version\": 2}").expect("json_26");
        let s26 = parse_w8b_26_copy_until_end_of_turn_spec(6, &n26).expect("copy_until_end_of_turn_26");
        let back26 = serde_json::to_value(&s26).expect("ser_26");
        assert!(back26.is_object());
        let n27: Value = serde_json::from_str("{\"card\": \"$source.zone_object\", \"characteristics\": {\"base_power\": 3, \"base_toughness\": 3, \"card_types\": [\"Creature\"], \"colors\": [\"W\", \"G\"], \"creature_subtypes\": [\"Llama\"], \"keywords\": [], \"remove_all_abilities\": false, \"retain_creature_subtypes\": true, \"retain_types\": true, \"schema_version\": 2}, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 2}").expect("json_27");
        let s27 = parse_w8b_27_apply_source_characteristics_unt_spec(6, &n27).expect("apply_source_characteristics_until_end_of_turn_27");
        let back27 = serde_json::to_value(&s27).expect("ser_27");
        assert!(back27.is_object());
        let n28: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature — Human Soldier\"}, \"controller\": \"$controller\", \"name\": \"Human Soldier Token\", \"op\": \"create_token\", \"quantity\": 1}").expect("json_28");
        let s28 = parse_w8b_28_create_token_spec(6, &n28).expect("create_token_28");
        let back28 = serde_json::to_value(&s28).expect("ser_28");
        assert!(back28.is_object());
        let n29: Value = serde_json::from_str("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("json_29");
        let s29 = parse_w8b_29_draw_spec(6, &n29).expect("draw_29");
        let back29 = serde_json::to_value(&s29).expect("ser_29");
        assert!(back29.is_object());
        let n30: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"counter.placement.quantity_replacement\", \"counter.producer.external_additional_entry\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Arwen, Weaver of Hope — Each other creature you control enters with a number of additional +1/+1 counters on it equal to Arwen's toughness.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"runtime_static_handler\", \"current_ability_fragment_required\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"entry_counter\": {\"add_mutant\": false, \"amount_source\": \"source_toughness\", \"excluded_subtype\": null, \"required_subtype\": null, \"schema_version\": 1}, \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.external-entry-counter.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"2f9959e2a16504015f75226c21326e2365dd055f4440a7520c47d54f60ffe0e5\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"92509dcd1617dd8f7b4ea0f238834d46771786ace20b8256e5b4fa5329d41081\", \"source_oracle_hash\": \"1fe27fac1182269e836a8ddcc58764918d97f358a006adee87ccb0c35026ef38\", \"source_rulings_hash\": \"3c7ed1fd437b4c5b7492de9d326621a7372287a1093c886622760fbe040c2f84\", \"source_span\": {\"end\": 115, \"line\": 1, \"start\": 0}, \"template_id\": \"external-additional-entry-counter-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:external-additional-entry-counter-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c0891157-f3dd-4866-866f-fd13e9be9633:static:front:n1\", \"source_span\": {\"end\": 115, \"line\": 1, \"start\": 0}, \"static_effects\": [{\"effect_nodes\": []}], \"targets\": null, \"timing_permissions\": {\"event\": \"zone.change\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"2f9959e2a16504015f75226c21326e2365dd055f4440a7520c47d54f60ffe0e5\", \"profile\": \"commander_review\", \"reachable\": [\"counter.placement.quantity_replacement\", \"counter.producer.external_additional_entry\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"counter.placement.quantity_replacement\", \"counter.producer.external_additional_entry\"], \"trusted\": true}, \"zone_permissions\": []}").expect("json_30");
        let s30 = parse_w8b_30_ability_ir_static_front_n1_spec(6, &n30).expect("ability_ir_static_front_n1_30");
        let back30 = serde_json::to_value(&s30).expect("ser_30");
        assert!(back30.is_object());
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31: Value = serde_json::from_str("{\"effects\": [{\"attachment_kind\": \"equipment\", \"entry_attachment_version\": 1, \"op\": \"attach\", \"source\": \"$source.zone_object\", \"target\": \"$event.entry_object\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}").expect("json_31");
        let s31 = parse_w8b_31_offer_optional_effect_spec(6, &n31).expect("offer_optional_effect_31");
        let back31 = serde_json::to_value(&s31).expect("ser_31");
        assert!(back31.is_object());
        let n32: Value = serde_json::from_str("{\"op\": \"copy_stack_item\", \"stack\": \"$target.0\"}").expect("json_32");
        let s32 = parse_w8b_32_copy_stack_item_spec(6, &n32).expect("copy_stack_item_32");
        let back32 = serde_json::to_value(&s32).expect("ser_32");
        assert!(back32.is_object());
        let n33: Value = serde_json::from_str("{\"from_player\": \"$target.0\", \"include_controlled_planeswalkers\": true, \"op\": \"protection_from_player_until_next_turn\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$stack\"}").expect("json_33");
        let s33 = parse_w8b_33_protection_from_player_until_nex_spec(6, &n33).expect("protection_from_player_until_next_turn_33");
        let back33 = serde_json::to_value(&s33).expect("ser_33");
        assert!(back33.is_object());
        let n34: Value = serde_json::from_str("{\"ability_id\": \"ability:ab1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"mana.activated.fixed_output\", \"mana.activated.restricted_fixed_output\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"choices\": [], \"complex_symbols\": [], \"discard_source\": false, \"energy_payment\": 0, \"exile_source\": false, \"life_payment\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"sacrifice_source\": true, \"source_counter_removal_cost\": null, \"tap_source\": false, \"text\": \"{1}, Sacrifice this creature\", \"uncompiled_costs\": [], \"untap_source\": false}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"activated\", \"label\": \"Darigaaz's Attendant — {1}, Sacrifice this creature: Add {B}{R}{G}.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_mana_ability\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{1}, Sacrifice this creature\", \"effect_text\": \"Add {B}{R}{G}.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 1, \"R\": 1, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{1}, Sacrifice this creature: Add {B}{R}{G}.\", \"sacrifice_source\": true, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}, {\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"c0ad16d7-2550-47e0-8581-0e22b27cb0d0:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{1}, Sacrifice this creature\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Add {B}{R}{G}.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [{\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 1, \"R\": 1, \"U\": 0, \"W\": 0}}], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": true, \"mana_spend_restriction\": null, \"oracle_line\": \"{1}, Sacrifice this creature: Add {B}{R}{G}.\", \"sacrifice_source\": true, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"3716ddee83d96314b1aad1e065f247007b4fecbae7fd7401b4ad14b613d4a6be\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"6ed5abe491913df33b966a74188cfc08c237e369b3b0508e617b0b78877bea37\", \"source_oracle_hash\": \"1a9fa1170c6cdcb43b6e4d8939e3b83d9c5401825a0e89ceaaca864c68ff6183\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 44, \"line\": 1, \"start\": 0}, \"template_id\": \"activated-mana-fixed-output-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:activated-mana-fixed-output-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c0ad16d7-2550-47e0-8581-0e22b27cb0d0:ability:ab1\", \"source_span\": {\"end\": 44, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"activate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"3716ddee83d96314b1aad1e065f247007b4fecbae7fd7401b4ad14b613d4a6be\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"mana.activated.fixed_output\", \"mana.activated.restricted_fixed_output\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"mana.activated.fixed_output\", \"mana.activated.restricted_fixed_output\"], \"trusted\": true}, \"zone_permissions\": []}").expect("json_34");
        let s34 = parse_w8b_34_ability_ir_ability_ab1_spec(6, &n34).expect("ability_ir_ability_ab1_34");
        let back34 = serde_json::to_value(&s34).expect("ser_34");
        assert!(back34.is_object());
        let n35: Value = serde_json::from_str("{\"ability_id\": \"ability:ab2\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"mana.activated.fixed_output\", \"mana.activated.luck_counter_color_choice\", \"mana.activated.restricted_fixed_output\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"choices\": [], \"complex_symbols\": [], \"discard_source\": false, \"energy_payment\": 0, \"exile_source\": false, \"life_payment\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"sacrifice_source\": false, \"source_counter_removal_cost\": null, \"tap_source\": true, \"text\": \"{T}\", \"uncompiled_costs\": [], \"untap_source\": false}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"activated\", \"label\": \"Gemstone Caverns — {T}: Add {C}. If Gemstone Caverns has a luck counter on it, instead add one mana of any color.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_mana_ability\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {C}. If Gemstone Caverns has a luck counter on it, instead add one mana of any color.\", \"life_payment\": 0, \"line_index\": 1, \"luck_counter_color_choice\": true, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 1, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {C}. If Gemstone Caverns has a luck counter on it, instead add one mana of any color.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.luck-counter-color.v5\", \"schema_version\": 5}, {\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"c0adbddc-b070-4c5f-afe0-0474c72a9251:ability:ab2\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{T}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": \"source_luck_counter_color_choice\", \"effect_text\": \"Add {C}. If Gemstone Caverns has a luck counter on it, instead add one mana of any color.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [{\"bundle\": {\"B\": 0, \"C\": 1, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": true, \"mana_spend_restriction\": null, \"oracle_line\": \"{T}: Add {C}. If Gemstone Caverns has a luck counter on it, instead add one mana of any color.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"2722efe8c8c54f7563399b1baea6013deab8a63a07fe4dddd86737599298df8a\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"ed8c40fe78fae372e1450b71a205086e6358b5d42a386211b6ff86e8d41a8ab4\", \"source_oracle_hash\": \"a13c11582e1f7d1f934097d9fd709fc587591153ab07cbf3a70382e6f0b5fd59\", \"source_rulings_hash\": \"7fdba37ed7d38c5a6424f6c77bbf00eb4e793b0e6323687ea370594eb9681d67\", \"source_span\": {\"end\": 298, \"line\": 2, \"start\": 204}, \"template_id\": \"activated-mana-luck-counter-color-v5\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:activated-mana-luck-counter-color-v5\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c0adbddc-b070-4c5f-afe0-0474c72a9251:ability:ab2\", \"source_span\": {\"end\": 298, \"line\": 2, \"start\": 204}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"activate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"2722efe8c8c54f7563399b1baea6013deab8a63a07fe4dddd86737599298df8a\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"mana.activated.fixed_output\", \"mana.activated.luck_counter_color_choice\", \"mana.activated.restricted_fixed_output\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"mana.activated.fixed_output\", \"mana.activated.luck_counter_color_choice\", \"mana.activated.restricted_fixed_output\"], \"trusted\": true}, \"zone_permissions\": []}").expect("json_35");
        let s35 = parse_w8b_35_ability_ir_ability_ab2_spec(6, &n35).expect("ability_ir_ability_ab2_35");
        let back35 = serde_json::to_value(&s35).expect("ser_35");
        assert!(back35.is_object());
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36: Value = serde_json::from_str("{\"amount\": 2, \"controlled_deathtouch_combat_poison_version\": 1, \"counter\": \"poison\", \"op\": \"place_player_counters\", \"source\": \"$source\", \"subjects\": \"target\", \"target\": \"$context.target\"}").expect("json_36");
        let s36 = parse_w8b_36_place_player_counters_spec(6, &n36).expect("place_player_counters_36");
        let back36 = serde_json::to_value(&s36).expect("ser_36");
        assert!(back36.is_object());
        let n37: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"bounce\"}").expect("json_37");
        let s37 = parse_w8b_37_bounce_spec(6, &n37).expect("bounce_37");
        let back37 = serde_json::to_value(&s37).expect("ser_37");
        assert!(back37.is_object());
        let n38: Value = serde_json::from_str("{\"condition\": {\"amount\": 1, \"counter_name\": null, \"kind\": \"query_count_at_least\", \"predicate\": null, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"chandra\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"planeswalker\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 2}, \"effects\": [{\"amount\": 5, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}], \"mechanic_ids\": [\"cr-120-damage\", \"cr-115-targets\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"amount\": 3, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}], \"otherwise_mechanic_ids\": [\"cr-120-damage\", \"cr-115-targets\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 8, \"target_binding\": {\"categories\": [\"permanent\"], \"controller_relation\": \"opponent\", \"count\": 1, \"types_any\": [\"creature\", \"planeswalker\"], \"zones\": [\"battlefield\"]}}").expect("json_38");
        let s38 = parse_w8b_38_apply_if_public_condition_spec(6, &n38).expect("apply_if_public_condition_38");
        let back38 = serde_json::to_value(&s38).expect("ser_38");
        assert!(back38.is_object());
        let n39: Value = serde_json::from_str("{\"bound\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"shrine\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"enchantment\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"count\": {\"maximum\": null, \"minimum\": 0}, \"destination\": \"battlefield\", \"enters_tapped_override\": true, \"op\": \"search\", \"reveal\": false, \"schema_version\": 8, \"selector\": {\"supertypes\": [\"basic\"], \"types\": [\"land\"]}, \"shuffle_after\": true, \"shuffle_before_placement\": false, \"zone\": \"library\"}").expect("json_39");
        let s39 = parse_w8b_39_search_spec(6, &n39).expect("search_39");
        let back39 = serde_json::to_value(&s39).expect("ser_39");
        assert!(back39.is_object());
        let n40: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"R\"], \"keywords\": [\"Flying\"], \"literal_token_name_version\": 1, \"power\": \"5\", \"toughness\": \"5\", \"type_line\": \"Token Creature — Dragon\"}, \"controller\": \"$controller\", \"name\": \"Dragon Token\", \"op\": \"create_token\", \"quantity\": 1}").expect("json_40");
        let s40 = parse_w8b_40_create_token_spec(6, &n40).expect("create_token_40");
        let back40 = serde_json::to_value(&s40).expect("ser_40");
        assert!(back40.is_object());
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41: Value = serde_json::from_str("{\"ability_id\": \"ability:ab1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"mana.activated.fixed_life_gain\", \"mana.activated.fixed_output\", \"mana.activated.fixed_result\", \"mana.activated.restricted_fixed_output\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"choices\": [], \"complex_symbols\": [], \"discard_source\": false, \"energy_payment\": 0, \"exile_source\": false, \"life_payment\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"sacrifice_source\": false, \"source_counter_removal_cost\": null, \"tap_source\": true, \"text\": \"{T}\", \"uncompiled_costs\": [], \"untap_source\": false}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"activated\", \"label\": \"Black Tom Cassidy — {T}: Add {G}. If you control another Mutant, you gain 1 life.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_mana_ability\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {G}. If you control another Mutant, you gain 1 life.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {G}. If you control another Mutant, you gain 1 life.\", \"result\": {\"amount\": 1, \"kind\": \"gain_controller_life\", \"schema_version\": 14}, \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-result.v2\", \"schema_version\": 2}, {\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"c0d20e66-deb6-4a20-a2c1-8a79514e3792:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{T}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Add {G}. If you control another Mutant, you gain 1 life.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"fixed_mana_result\": {\"amount\": 1, \"kind\": \"gain_controller_life\", \"schema_version\": 14}, \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": true, \"mana_spend_restriction\": null, \"oracle_line\": \"{T}: Add {G}. If you control another Mutant, you gain 1 life.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"399f337f885b134a7eda4cc6abb1d55581ab9aa2b74a47d8b41357105e412057\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"bc46ec73e4959f2b3373050928d4c1594a01d5d6e8cc4edd27dc1efc1ecebc55\", \"source_oracle_hash\": \"d73a1d1707bb60dc67f2f661e9ea04420c6fa1193712a850bbe363587a742730\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 61, \"line\": 1, \"start\": 0}, \"template_id\": \"activated-mana-fixed-result-v2\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:activated-mana-fixed-result-v2\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c0d20e66-deb6-4a20-a2c1-8a79514e3792:ability:ab1\", \"source_span\": {\"end\": 61, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"activate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"399f337f885b134a7eda4cc6abb1d55581ab9aa2b74a47d8b41357105e412057\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"damage.amount.positive\", \"damage.prevention.persistent_amount\", \"damage.prevention.static_fixed\", \"damage.replacement.static_quantity\", \"damage.result.player_life\", \"life.change.effect\", \"mana.activated.fixed_life_gain\", \"mana.activated.fixed_output\", \"mana.activated.fixed_result\", \"mana.activated.restricted_fixed_output\", \"untap.step.exert_player\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"mana.activated.fixed_life_gain\", \"mana.activated.fixed_output\", \"mana.activated.fixed_result\", \"mana.activated.restricted_fixed_output\"], \"trusted\": true}, \"zone_permissions\": []}").expect("json_41");
        let s41 = parse_w8b_41_ability_ir_ability_ab1_spec(6, &n41).expect("ability_ir_ability_ab1_41");
        let back41 = serde_json::to_value(&s41).expect("ser_41");
        assert!(back41.is_object());
        let n42: Value = serde_json::from_str("{\"aura\": \"$card\", \"card\": \"$target.0\", \"op\": \"prepare_graveyard_creature_aura\"}").expect("json_42");
        let s42 = parse_w8b_42_prepare_graveyard_creature_aura_spec(6, &n42).expect("prepare_graveyard_creature_aura_42");
        let back42 = serde_json::to_value(&s42).expect("ser_42");
        assert!(back42.is_object());
        let n43: Value = serde_json::from_str("{\"condition\": {\"amount\": null, \"counter_name\": null, \"kind\": \"controller_has_citys_blessing\", \"schema_version\": 1}, \"effects\": [{\"count\": 3, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"mechanic_ids\": [\"cr-121-drawing-a-card\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"count\": 2, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"otherwise_mechanic_ids\": [\"cr-121-drawing-a-card\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 3}").expect("json_43");
        let s43 = parse_w8b_43_apply_if_public_condition_spec(6, &n43).expect("apply_if_public_condition_43");
        let back43 = serde_json::to_value(&s43).expect("ser_43");
        assert!(back43.is_object());
        let n44: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"destroy\"}").expect("json_44");
        let s44 = parse_w8b_44_destroy_spec(6, &n44).expect("destroy_44");
        let back44 = serde_json::to_value(&s44).expect("ser_44");
        assert!(back44.is_object());
        let n45: Value = serde_json::from_str("{\"amount\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_event_amount\", \"schema_version\": 1}, \"op\": \"lose_life\", \"player\": {\"kind\": \"occurrence_controller_information\", \"schema_version\": 1}}").expect("json_45");
        let s45 = parse_w8b_45_lose_life_spec(6, &n45).expect("lose_life_45");
        let back45 = serde_json::to_value(&s45).expect("ser_45");
        assert!(back45.is_object());
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let n: Value = serde_json::from_str("{\"amount\": 5, \"fixed_target_controller_damage\": {\"controller_amount\": 3, \"schema_version\": 1, \"target_amount\": 2}, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}").expect("json");
        assert!(parse_w8b_01_damage_fixed_set_spec(5, &n).is_err());
        assert!(parse_w8b_01_damage_fixed_set_spec(0, &n).is_err());
    }

    #[test]
    fn rejects_unknown_keys_and_checks_exact_keys() {
        let mut n: Value = serde_json::from_str("{\"amount\": 5, \"fixed_target_controller_damage\": {\"controller_amount\": 3, \"schema_version\": 1, \"target_amount\": 2}, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}").expect("json");
        let obj = n.as_object_mut().expect("object");
        assert!(has_exact_keys(obj, K01_EXACT_KEYS));
        obj.insert("__unexpected_key__".to_string(), json!(true));
        assert!(!has_exact_keys(obj, K01_EXACT_KEYS));
        assert!(parse_w8b_01_damage_fixed_set_spec(6, &n).is_err());
    }
}
