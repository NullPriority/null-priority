//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` singleton (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` whose `oracle_id` starts with
//! hex `4` or `5` (skipping already-covered `w8_*.rs` / `w8_reports/*.json`),
//! joined 45/45 against `corpus_enriched_jsonl` (see
//! `w8_reports/w8t_03_bulk_sing_03.json`).
//!
//! Covered entries (45 distinct cards, hex `4`/`5`):
//!  1. `fixed_bolster` (`BulkSing03E01FixedBolsterSpec`) — Sandsteppe War Riders [461c0c37, trigger:front:n2, effect_op_singleton]
//!  2. `for_the_ancestors_choose_and_look` (`BulkSing03E02ForTheAncestorsChooseAndLookSpec`) — For the Ancestors [4caa3c55, spell:front, effect_op_singleton]
//!  3. `grant_turn_creature_target_prohibition` (`BulkSing03E03GrantTurnCreatureTargetProhibitionSpec`) — Veilstone Amulet [55e21534, trigger:front:n1, effect_op_singleton]
//!  4. `set_day_night` (`BulkSing03E04SetDayNightSpec`) — Into the Night [58c131f3, spell:front, effect_op_singleton]
//!  5. `sphinx_bone_wand_charge_counter_burn` (`BulkSing03E05SphinxBoneWandChargeCounterBurnSpec`) — Sphinx-Bone Wand [4b9e529c, trigger:front:n1, effect_op_singleton]
//!  6. `unbound_flourishing_copy_x_object` (`BulkSing03E06UnboundFlourishingCopyXObjectSpec`) — Unbound Flourishing [4db030f5, trigger:front:n2, effect_op_singleton]
//!  7. `untap` (`BulkSing03E07UntapSpec`) — Thousand-Year Elixir [4dc5726e, static:front:n1, solo_native_template_singleton]
//!  8. `choose_cards_apnap` (`BulkSing03E08ChooseCardsApnapSpec`) — Wrench Mind [484eeb13, spell:front, solo_native_template_singleton]
//!  9. `order_library_top` (`BulkSing03E09OrderLibraryTopSpec`) — Soothsaying [517b702a, ability:ab2, solo_native_template_singleton]
//! 10. `damage` (`BulkSing03E10DamageSpec`) — Electrodominance [4a59d86e, spell:front, solo_native_template_singleton]
//! 11. `draw` (`BulkSing03E11DrawSpec`) — Stupefying Touch [566eafea, static:front:n3, solo_native_template_singleton]
//! 12. `exile_until_nonland_then_cast` (`BulkSing03E12ExileUntilNonlandThenCastSpec`) — Breaching Dragonstorm [5370ee80, trigger:front:n1, solo_native_template_singleton]
//! 13. `copy_stack_item` (`BulkSing03E13CopyStackItemSpec`) — Ivy, Gleeful Spellthief [55ad6a6b, trigger:front:n2, solo_native_template_singleton]
//! 14. `choose_creature_type` (`BulkSing03E14ChooseCreatureTypeSpec`) — Riptide Shapeshifter [49f292ab, ability:ab1, solo_native_template_singleton]
//! 15. `coerced_confession_mill_four_draw_creatures` (`BulkSing03E15CoercedConfessionMillFourDrawCreaturesSpec`) — Coerced Confession [49b84c50, spell:front, solo_native_template_singleton]
//! 16. `set_types` (`BulkSing03E16SetTypesSpec`) — Swift Reconfiguration [5d47e820, static:front:n3, solo_native_template_singleton]
//! 17. `gain_control` (`BulkSing03E17GainControlSpec`) — Grip of Phyresis [4c95b2fe, spell:front, solo_native_template_singleton]
//! 18. `offer_optional_effect` (`BulkSing03E18OfferOptionalEffectSpec`) — Hordewing Skaab [485dea0d, trigger:front:n3, solo_native_template_singleton]
//! 19. `create_damage_redirection` (`BulkSing03E19CreateDamageRedirectionSpec`) — Saving Grace [50ddbea3, trigger:front:n3, solo_native_template_singleton]
//! 20. `counter_unless_pay` (`BulkSing03E20CounterUnlessPaySpec`) — Mindswipe [4682c39e, spell:front, solo_native_template_singleton]
//! 21. `counter_stack_target` (`BulkSing03E21CounterStackTargetSpec`) — Siren Stormtamer [59c7496b, ability:ab2, solo_native_template_singleton]
//! 22. `counter_stack_target` (`BulkSing03E22CounterStackTargetSpec`) — Diplomatic Escort [55cc14d0, ability:ab1, solo_native_template_singleton]
//! 23. `counter_stack_target` (`BulkSing03E23CounterStackTargetSpec`) — Voracious Greatshark [5d96840e, trigger:front:n2, solo_native_template_singleton]
//! 24. `create_token` (`BulkSing03E24CreateTokenSpec`) — Skirk Ridge Exhumer [4ed9bccf, ability:ab1, solo_native_template_singleton]
//! 25. `offer_optional_mana_payment` (`BulkSing03E25OfferOptionalManaPaymentSpec`) — Jötun Grunt [43fbfeec, trigger:front:n1, solo_native_template_singleton]
//! 26. `damage_fixed_set` (`BulkSing03E26DamageFixedSetSpec`) — Thunderwave [43de944b, spell:front, solo_native_template_singleton]
//! 27. `damage` (`BulkSing03E27DamageSpec`) — Banefire [5eff8a06, spell:front, solo_native_template_singleton]
//! 28. `damage` (`BulkSing03E28DamageSpec`) — Dynavolt Tower [59f56dd9, ability:ab2, solo_native_template_singleton]
//! 29. `choose_damage_source` (`BulkSing03E29ChooseDamageSourceSpec`) — New Way Forward [429368e6, spell:front, solo_native_template_singleton]
//! 30. `damage` (`BulkSing03E30DamageSpec`) — Goblin Test Pilot [4760bb87, ability:ab2, solo_native_template_singleton]
//! 31. `damage_fixed_set` (`BulkSing03E31DamageFixedSetSpec`) — Lavalanche [4475e9a7, spell:front, solo_native_template_singleton]
//! 32. `destroy_all` (`BulkSing03E32DestroyAllSpec`) — Forced March [457dc141, spell:front, solo_native_template_singleton]
//! 33. `destroy_targets` (`BulkSing03E33DestroyTargetsSpec`) — Storm, Shaker of Skies [5d936655, trigger:front:n2, solo_native_template_singleton]
//! 34. `destroy_targets` (`BulkSing03E34DestroyTargetsSpec`) — Force of Vigor [5f627e45, spell:front, solo_native_template_singleton]
//! 35. `destroy` (`BulkSing03E35DestroySpec`) — Wild Magic Surge [41d16975, spell:front, solo_native_template_singleton]
//! 36. `destroy` (`BulkSing03E36DestroySpec`) — Tectonic Edge [4927150d, ability:ab2, solo_native_template_singleton]
//! 37. `destroy` (`BulkSing03E37DestroySpec`) — Spirit Mirror [42e041c0, ability:ab2, solo_native_template_singleton]
//! 38. `drain_each_opponent` (`BulkSing03E38DrainEachOpponentSpec`) — Kami of Jealous Thirst [5973d8f6, ability:ab2, solo_native_template_singleton]
//! 39. `exile_each_library_top_private_free_play` (`BulkSing03E39ExileEachLibraryTopPrivateFreePlaySpec`) — Extract Power [5c30a92b, spell:front, solo_native_template_singleton]
//! 40. `choose_objects` (`BulkSing03E40ChooseObjectsSpec`) — Aetherworks Marvel [470ec98e, ability:ab2, solo_native_template_singleton]
//! 41. `place_player_counters` (`BulkSing03E41PlacePlayerCountersSpec`) — Jolted Awake [4306a9e5, spell:front, solo_native_template_singleton]
//! 42. `destroy_targets` (`BulkSing03E42DestroyTargetsSpec`) — Necron Deathmark [45866598, trigger:front:n2, solo_native_template_singleton]
//! 43. `surveil` (`BulkSing03E43SurveilSpec`) — Dream Eater [4ec84bb3, trigger:front:n3, solo_native_template_singleton]
//! 44. `put_counters_on_grouped_targets` (`BulkSing03E44PutCountersOnGroupedTargetsSpec`) — Filigree Vector [44b90948, trigger:front:n1, solo_native_template_singleton]
//! 45. `mysterious_stranger_exile` (`BulkSing03E45MysteriousStrangerExileSpec`) — Mysterious Stranger [4cd2e1c2, trigger:front:n2, solo_native_template_singleton]
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! exact-key checks via local 2-arg `fn has_exact_keys`, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_03;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route each opcode/template to its corresponding
//!    `super::w8_bulk_sing_03::parse_<slug>_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_03_SCHEMA_VERSION: u16 = 6;

const KEYS_BULKSING03E01FIXEDBOLSTERSPEC: &[&str] = &["amount", "op", "player"];
const KEYS_BULKSING03E02FORTHEANCESTORSCHOOSEANDLOOKSPEC: &[&str] = &["look_count", "op", "player"];
const KEYS_BULKSING03E03GRANTTURNCREATURETARGETPROHIBITIONSPEC: &[&str] = &["op", "player", "schema_version"];
const KEYS_BULKSING03E04SETDAYNIGHTSPEC: &[&str] = &["designation", "op"];
const KEYS_BULKSING03E05SPHINXBONEWANDCHARGECOUNTERBURNSPEC: &[&str] = &["op", "player", "version"];
const KEYS_BULKSING03E06UNBOUNDFLOURISHINGCOPYXOBJECTSPEC: &[&str] = &["may_choose_new_targets", "op", "unbound_flourishing_copy_version"];
const KEYS_BULKSING03E07UNTAPSPEC: &[&str] = &["card", "op"];
const KEYS_BULKSING03E08CHOOSECARDSAPNAPSPEC: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "target", "then", "zone"];
const KEYS_BULKSING03E08CHOOSECARDSAPNAPSPECCOUNT: &[&str] = &["fallback_count", "kind", "qualifying_queries", "schema_version"];
const KEYS_BULKSING03E09ORDERLIBRARYTOPSPEC: &[&str] = &["announced_top_order", "count", "op", "player"];
const KEYS_BULKSING03E09ORDERLIBRARYTOPSPECCOUNT: &[&str] = &["coefficient", "kind", "schema_version"];
const KEYS_BULKSING03E10DAMAGESPEC: &[&str] = &["amount", "op", "source", "target"];
const KEYS_BULKSING03E10DAMAGESPECAMOUNT: &[&str] = &["coefficient", "kind", "schema_version"];
const KEYS_BULKSING03E11DRAWSPEC: &[&str] = &["count", "op", "player", "private"];
const KEYS_BULKSING03E12EXILEUNTILNONLANDTHENCASTSPEC: &[&str] = &["nonland_cast_limit", "op", "player", "schema_version"];
const KEYS_BULKSING03E13COPYSTACKITEMSPEC: &[&str] = &["copy_source", "fixed_source_cast_copy_version", "op", "stack"];
const KEYS_BULKSING03E14CHOOSECREATURETYPESPEC: &[&str] = &["chosen_creature_type_result", "op"];
const KEYS_BULKSING03E14CHOOSECREATURETYPESPECCHOSENCREATURETYPERESULT: &[&str] = &["result", "schema_version"];
const KEYS_BULKSING03E15COERCEDCONFESSIONMILLFOURDRAWCREATURESSPEC: &[&str] = &["op", "player", "version"];
const KEYS_BULKSING03E16SETTYPESSPEC: &[&str] = &["field", "op", "values"];
const KEYS_BULKSING03E17GAINCONTROLSPEC: &[&str] = &["card", "controller", "duration", "op", "source"];
const KEYS_BULKSING03E18OFFEROPTIONALEFFECTSPEC: &[&str] = &["effects", "grouped_combat_opponent_draw_discard", "op", "player"];
const KEYS_BULKSING03E19CREATEDAMAGEREDIRECTIONSPEC: &[&str] = &["consume_on_application", "controller_damage_redirection", "destination", "op", "source"];
const KEYS_BULKSING03E19CREATEDAMAGEREDIRECTIONSPECDESTINATION: &[&str] = &["kind", "relation", "required_card_type", "schema_version"];
const KEYS_BULKSING03E20COUNTERUNLESSPAYSPEC: &[&str] = &["cost", "counter_payment_followup", "op", "player", "schema_version", "stack"];
const KEYS_BULKSING03E20COUNTERUNLESSPAYSPECCOST: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];
const KEYS_BULKSING03E20COUNTERUNLESSPAYSPECCOSTGENERIC: &[&str] = &["coefficient", "kind", "schema_version"];
const KEYS_BULKSING03E20COUNTERUNLESSPAYSPECCOUNTERPAYMENTFOLLOWUP: &[&str] = &["effect", "mechanic_ids", "when"];
const KEYS_BULKSING03E20COUNTERUNLESSPAYSPECCOUNTERPAYMENTFOLLOWUPEFFECT: &[&str] = &["amount", "op", "source", "target"];
const KEYS_BULKSING03E20COUNTERUNLESSPAYSPECCOUNTERPAYMENTFOLLOWUPEFFECTAMOUNT: &[&str] = &["coefficient", "kind", "schema_version"];
const KEYS_BULKSING03E21COUNTERSTACKTARGETSPEC: &[&str] = &["op", "stack"];
const KEYS_BULKSING03E22COUNTERSTACKTARGETSPEC: &[&str] = &["op", "stack"];
const KEYS_BULKSING03E23COUNTERSTACKTARGETSPEC: &[&str] = &["op", "stack"];
const KEYS_BULKSING03E24CREATETOKENSPEC: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const KEYS_BULKSING03E24CREATETOKENSPECCHARACTERISTICS: &[&str] = &["ability_fragments", "colors", "literal_token_name_version", "power", "toughness", "type_line"];
const KEYS_BULKSING03E24CREATETOKENSPECCHARACTERISTICSABILITYFRAGMENTSITEM: &[&str] = &["kind", "value"];
const KEYS_BULKSING03E24CREATETOKENSPECCHARACTERISTICSABILITYFRAGMENTSITEMVALUE: &[&str] = &["ability_id", "event", "label", "schema_version", "semantic_key"];
const KEYS_BULKSING03E25OFFEROPTIONALMANAPAYMENTSPEC: &[&str] = &["op", "player", "schema_version", "source", "upkeep_graveyard_library_cost"];
const KEYS_BULKSING03E25OFFEROPTIONALMANAPAYMENTSPECUPKEEPGRAVEYARDLIBRARYCOST: &[&str] = &["schema_version", "unit_size"];
const KEYS_BULKSING03E26DAMAGEFIXEDSETSPEC: &[&str] = &["op", "rolled_creature_damage_table", "source"];
const KEYS_BULKSING03E27DAMAGESPEC: &[&str] = &["amount", "announced_x_damage_counter_and_prevention_version", "op", "source", "target"];
const KEYS_BULKSING03E27DAMAGESPECAMOUNT: &[&str] = &["coefficient", "kind", "schema_version"];
const KEYS_BULKSING03E28DAMAGESPEC: &[&str] = &["amount", "op", "source", "target"];
const KEYS_BULKSING03E29CHOOSEDAMAGESOURCESPEC: &[&str] = &["op", "prompt", "shield", "source_predicate"];
const KEYS_BULKSING03E29CHOOSEDAMAGESOURCESPECSHIELD: &[&str] = &["duration", "mode", "op", "source", "subject", "triggered_ability"];
const KEYS_BULKSING03E29CHOOSEDAMAGESOURCESPECSHIELDTRIGGEREDABILITY: &[&str] = &["label", "results", "source", "target_schema"];
const KEYS_BULKSING03E30DAMAGESPEC: &[&str] = &["amount", "op", "random_activation_target_version", "source", "target"];
const KEYS_BULKSING03E31DAMAGEFIXEDSETSPEC: &[&str] = &["amount", "op", "source", "target_and_controlled_creatures_version"];
const KEYS_BULKSING03E31DAMAGEFIXEDSETSPECAMOUNT: &[&str] = &["coefficient", "kind", "schema_version"];
const KEYS_BULKSING03E32DESTROYALLSPEC: &[&str] = &["op", "set", "source"];
const KEYS_BULKSING03E32DESTROYALLSPECSET: &[&str] = &["controller_relation", "exclude_source", "mana_value_filter", "query", "target_controller"];
const KEYS_BULKSING03E32DESTROYALLSPECSETMANAVALUEFILTER: &[&str] = &["comparison", "schema_version", "value"];
const KEYS_BULKSING03E32DESTROYALLSPECSETMANAVALUEFILTERVALUE: &[&str] = &["coefficient", "kind", "schema_version"];
const KEYS_BULKSING03E33DESTROYTARGETSSPEC: &[&str] = &["cards", "maximum_targets", "op"];
const KEYS_BULKSING03E34DESTROYTARGETSSPEC: &[&str] = &["cards", "maximum_targets", "op"];
const KEYS_BULKSING03E35DESTROYSPEC: &[&str] = &["card", "followup", "op"];
const KEYS_BULKSING03E35DESTROYSPECFOLLOWUP: &[&str] = &["kind", "schema_version"];
const KEYS_BULKSING03E36DESTROYSPEC: &[&str] = &["card", "op"];
const KEYS_BULKSING03E37DESTROYSPEC: &[&str] = &["card", "op"];
const KEYS_BULKSING03E38DRAINEACHOPPONENTSPEC: &[&str] = &["amount", "op"];
const KEYS_BULKSING03E39EXILEEACHLIBRARYTOPPRIVATEFREEPLAYSPEC: &[&str] = &["op", "player", "schema_version"];
const KEYS_BULKSING03E40CHOOSEOBJECTSSPEC: &[&str] = &["op", "player", "revealed_library_cast_by_mana_value"];
const KEYS_BULKSING03E41PLACEPLAYERCOUNTERSSPEC: &[&str] = &["amount", "counter", "op", "source", "subjects"];
const KEYS_BULKSING03E42DESTROYTARGETSSPEC: &[&str] = &["cards", "maximum_targets", "op"];
const KEYS_BULKSING03E43SURVEILSPEC: &[&str] = &["count", "op", "player", "surveil_return_version"];
const KEYS_BULKSING03E44PUTCOUNTERSONGROUPEDTARGETSSPEC: &[&str] = &["etb_grouped_target_counters_version", "groups", "op"];
const KEYS_BULKSING03E44PUTCOUNTERSONGROUPEDTARGETSSPECGROUPSITEM: &[&str] = &["amount", "counter_name", "group_id", "target_type"];
const KEYS_BULKSING03E45MYSTERIOUSSTRANGEREXILESPEC: &[&str] = &["op", "player", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_03_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_SING_03_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn parse_strict_object<T>(
    schema_version: u16,
    node: &Value,
    label: &str,
    expected_keys: &[&str],
    expected_op: &str,
) -> LoweringResult<T>
where
    T: for<'de> Deserialize<'de>,
{
    require_schema_v6(schema_version, label)?;
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label}: expected JSON object")))?;
    if !has_exact_keys(obj, expected_keys) {
        return Err(LoweringError::native(format!(
            "{label}: unexpected key set; expected {expected_keys:?}"
        )));
    }
    let actual_op = obj.get("op").and_then(Value::as_str).unwrap_or("");
    if actual_op != expected_op {
        return Err(LoweringError::native(format!(
            "{label}: expected op `{expected_op}`, got `{actual_op}`"
        )));
    }
    serde_json::from_value::<T>(node.clone())
        .map_err(|err| LoweringError::native(format!("{label}: decode failed: {err}")))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs (all structs use `#[serde(deny_unknown_fields)]`)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E01FixedBolsterSpec {
    pub amount: String,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E02ForTheAncestorsChooseAndLookSpec {
    pub look_count: i64,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E03GrantTurnCreatureTargetProhibitionSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E04SetDayNightSpec {
    pub designation: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E05SphinxBoneWandChargeCounterBurnSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E06UnboundFlourishingCopyXObjectSpec {
    pub may_choose_new_targets: bool,
    pub op: String,
    pub unbound_flourishing_copy_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E07UntapSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E08ChooseCardsApnapSpecCount {
    pub fallback_count: i64,
    pub kind: String,
    pub qualifying_queries: Vec<Value>,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E08ChooseCardsApnapSpec {
    pub actor: String,
    pub count: BulkSing03E08ChooseCardsApnapSpecCount,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: Map<String, Value>,
    pub prompt: String,
    pub target: String,
    pub then: String,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E09OrderLibraryTopSpecCount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E09OrderLibraryTopSpec {
    pub announced_top_order: i64,
    pub count: BulkSing03E09OrderLibraryTopSpecCount,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E10DamageSpecAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E10DamageSpec {
    pub amount: BulkSing03E10DamageSpecAmount,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E11DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E12ExileUntilNonlandThenCastSpec {
    pub nonland_cast_limit: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E13CopyStackItemSpec {
    pub copy_source: String,
    pub fixed_source_cast_copy_version: i64,
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E14ChooseCreatureTypeSpecChosenCreatureTypeResult {
    pub result: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E14ChooseCreatureTypeSpec {
    pub chosen_creature_type_result: BulkSing03E14ChooseCreatureTypeSpecChosenCreatureTypeResult,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E15CoercedConfessionMillFourDrawCreaturesSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E16SetTypesSpec {
    pub field: String,
    pub op: String,
    pub values: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E17GainControlSpec {
    pub card: String,
    pub controller: String,
    pub duration: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E18OfferOptionalEffectSpec {
    pub effects: Vec<Value>,
    pub grouped_combat_opponent_draw_discard: i64,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E19CreateDamageRedirectionSpecDestination {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E19CreateDamageRedirectionSpec {
    pub consume_on_application: bool,
    pub controller_damage_redirection: String,
    pub destination: BulkSing03E19CreateDamageRedirectionSpecDestination,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E20CounterUnlessPaySpecCostGENERIC {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E20CounterUnlessPaySpecCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: BulkSing03E20CounterUnlessPaySpecCostGENERIC,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E20CounterUnlessPaySpecCounterPaymentFollowupEffectAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E20CounterUnlessPaySpecCounterPaymentFollowupEffect {
    pub amount: BulkSing03E20CounterUnlessPaySpecCounterPaymentFollowupEffectAmount,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E20CounterUnlessPaySpecCounterPaymentFollowup {
    pub effect: BulkSing03E20CounterUnlessPaySpecCounterPaymentFollowupEffect,
    pub mechanic_ids: Vec<String>,
    pub when: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E20CounterUnlessPaySpec {
    pub cost: BulkSing03E20CounterUnlessPaySpecCost,
    pub counter_payment_followup: BulkSing03E20CounterUnlessPaySpecCounterPaymentFollowup,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E21CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E22CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E23CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E24CreateTokenSpecCharacteristicsAbilityFragmentsItemValue {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: i64,
    pub semantic_key: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E24CreateTokenSpecCharacteristicsAbilityFragmentsItem {
    pub kind: String,
    pub value: BulkSing03E24CreateTokenSpecCharacteristicsAbilityFragmentsItemValue,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E24CreateTokenSpecCharacteristics {
    pub ability_fragments: Vec<BulkSing03E24CreateTokenSpecCharacteristicsAbilityFragmentsItem>,
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E24CreateTokenSpec {
    pub characteristics: BulkSing03E24CreateTokenSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E25OfferOptionalManaPaymentSpecUpkeepGraveyardLibraryCost {
    pub schema_version: i64,
    pub unit_size: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E25OfferOptionalManaPaymentSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
    pub upkeep_graveyard_library_cost: BulkSing03E25OfferOptionalManaPaymentSpecUpkeepGraveyardLibraryCost,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E26DamageFixedSetSpec {
    pub op: String,
    pub rolled_creature_damage_table: i64,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E27DamageSpecAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E27DamageSpec {
    pub amount: BulkSing03E27DamageSpecAmount,
    pub announced_x_damage_counter_and_prevention_version: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E28DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E29ChooseDamageSourceSpecShieldTriggeredAbility {
    pub label: String,
    pub results: Vec<Value>,
    pub source: String,
    pub target_schema: Map<String, Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E29ChooseDamageSourceSpecShield {
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub source: String,
    pub subject: String,
    pub triggered_ability: BulkSing03E29ChooseDamageSourceSpecShieldTriggeredAbility,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E29ChooseDamageSourceSpec {
    pub op: String,
    pub prompt: String,
    pub shield: BulkSing03E29ChooseDamageSourceSpecShield,
    pub source_predicate: Map<String, Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E30DamageSpec {
    pub amount: i64,
    pub op: String,
    pub random_activation_target_version: i64,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E31DamageFixedSetSpecAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E31DamageFixedSetSpec {
    pub amount: BulkSing03E31DamageFixedSetSpecAmount,
    pub op: String,
    pub source: String,
    pub target_and_controlled_creatures_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E32DestroyAllSpecSetManaValueFilterValue {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E32DestroyAllSpecSetManaValueFilter {
    pub comparison: String,
    pub schema_version: i64,
    pub value: BulkSing03E32DestroyAllSpecSetManaValueFilterValue,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E32DestroyAllSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub mana_value_filter: BulkSing03E32DestroyAllSpecSetManaValueFilter,
    pub query: Map<String, Value>,
    pub target_controller: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E32DestroyAllSpec {
    pub op: String,
    pub set: BulkSing03E32DestroyAllSpecSet,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E33DestroyTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E34DestroyTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E35DestroySpecFollowup {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E35DestroySpec {
    pub card: String,
    pub followup: BulkSing03E35DestroySpecFollowup,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E36DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E37DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E38DrainEachOpponentSpec {
    pub amount: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E39ExileEachLibraryTopPrivateFreePlaySpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E40ChooseObjectsSpec {
    pub op: String,
    pub player: String,
    pub revealed_library_cast_by_mana_value: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E41PlacePlayerCountersSpec {
    pub amount: i64,
    pub counter: String,
    pub op: String,
    pub source: String,
    pub subjects: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E42DestroyTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E43SurveilSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub surveil_return_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E44PutCountersOnGroupedTargetsSpecGroupsItem {
    pub amount: i64,
    pub counter_name: String,
    pub group_id: String,
    pub target_type: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E44PutCountersOnGroupedTargetsSpec {
    pub etb_grouped_target_counters_version: i64,
    pub groups: Vec<BulkSing03E44PutCountersOnGroupedTargetsSpecGroupsItem>,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkSing03E45MysteriousStrangerExileSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Public Schema-v6+ Parser Entrypoints (45 entries)
// ---------------------------------------------------------------------------

/// Parses `fixed_bolster` (`461c0c37-7213-4ece-91f7-934e6a1a8d64`, `trigger:front:n2`) under strict schema >= 6 validation.
pub fn parse_fixed_bolster_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E01FixedBolsterSpec> {
    parse_strict_object(
        schema_version,
        node,
        "fixed_bolster",
        KEYS_BULKSING03E01FIXEDBOLSTERSPEC,
        "fixed_bolster",
    )
}

/// Parses `for_the_ancestors_choose_and_look` (`4caa3c55-41b3-48a3-b6a8-4d23aff7d00d`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_for_the_ancestors_choose_and_look_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E02ForTheAncestorsChooseAndLookSpec> {
    parse_strict_object(
        schema_version,
        node,
        "for_the_ancestors_choose_and_look",
        KEYS_BULKSING03E02FORTHEANCESTORSCHOOSEANDLOOKSPEC,
        "for_the_ancestors_choose_and_look",
    )
}

/// Parses `grant_turn_creature_target_prohibition` (`55e21534-ec3e-46e1-8faf-59f0c3d48128`, `trigger:front:n1`) under strict schema >= 6 validation.
pub fn parse_grant_turn_creature_target_prohibition_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E03GrantTurnCreatureTargetProhibitionSpec> {
    parse_strict_object(
        schema_version,
        node,
        "grant_turn_creature_target_prohibition",
        KEYS_BULKSING03E03GRANTTURNCREATURETARGETPROHIBITIONSPEC,
        "grant_turn_creature_target_prohibition",
    )
}

/// Parses `set_day_night` (`58c131f3-c623-4324-b061-9535018676b6`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_set_day_night_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E04SetDayNightSpec> {
    parse_strict_object(
        schema_version,
        node,
        "set_day_night",
        KEYS_BULKSING03E04SETDAYNIGHTSPEC,
        "set_day_night",
    )
}

/// Parses `sphinx_bone_wand_charge_counter_burn` (`4b9e529c-4fbd-4944-828d-7fbc8f26c991`, `trigger:front:n1`) under strict schema >= 6 validation.
pub fn parse_sphinx_bone_wand_charge_counter_burn_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E05SphinxBoneWandChargeCounterBurnSpec> {
    parse_strict_object(
        schema_version,
        node,
        "sphinx_bone_wand_charge_counter_burn",
        KEYS_BULKSING03E05SPHINXBONEWANDCHARGECOUNTERBURNSPEC,
        "sphinx_bone_wand_charge_counter_burn",
    )
}

/// Parses `unbound_flourishing_copy_x_object` (`4db030f5-d7c4-4aa0-ae2e-12943e2683d7`, `trigger:front:n2`) under strict schema >= 6 validation.
pub fn parse_unbound_flourishing_copy_x_object_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E06UnboundFlourishingCopyXObjectSpec> {
    parse_strict_object(
        schema_version,
        node,
        "unbound_flourishing_copy_x_object",
        KEYS_BULKSING03E06UNBOUNDFLOURISHINGCOPYXOBJECTSPEC,
        "unbound_flourishing_copy_x_object",
    )
}

/// Parses `untap` (`4dc5726e-2f7e-4c2b-9616-c3301d212f78`, `static:front:n1`) under strict schema >= 6 validation.
pub fn parse_untap_4dc5726e_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E07UntapSpec> {
    parse_strict_object(
        schema_version,
        node,
        "untap__4dc5726e",
        KEYS_BULKSING03E07UNTAPSPEC,
        "untap",
    )
}

/// Parses `choose_cards_apnap` (`484eeb13-fe74-45fe-b089-7beec87cfcdb`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_choose_cards_apnap_484eeb13_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E08ChooseCardsApnapSpec> {
    parse_strict_object(
        schema_version,
        node,
        "choose_cards_apnap__484eeb13",
        KEYS_BULKSING03E08CHOOSECARDSAPNAPSPEC,
        "choose_cards_apnap",
    )
}

/// Parses `order_library_top` (`517b702a-2c5c-40d7-825e-6c674019b298`, `ability:ab2`) under strict schema >= 6 validation.
pub fn parse_order_library_top_517b702a_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E09OrderLibraryTopSpec> {
    parse_strict_object(
        schema_version,
        node,
        "order_library_top__517b702a",
        KEYS_BULKSING03E09ORDERLIBRARYTOPSPEC,
        "order_library_top",
    )
}

/// Parses `damage` (`4a59d86e-405d-4c70-b2a5-c64f5cecfd9e`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_damage_4a59d86e_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E10DamageSpec> {
    parse_strict_object(
        schema_version,
        node,
        "damage__4a59d86e",
        KEYS_BULKSING03E10DAMAGESPEC,
        "damage",
    )
}

/// Parses `draw` (`566eafea-c8c2-43d6-b491-f20de276cdb6`, `static:front:n3`) under strict schema >= 6 validation.
pub fn parse_draw_566eafea_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E11DrawSpec> {
    parse_strict_object(
        schema_version,
        node,
        "draw__566eafea",
        KEYS_BULKSING03E11DRAWSPEC,
        "draw",
    )
}

/// Parses `exile_until_nonland_then_cast` (`5370ee80-0354-454f-a16e-ec133e432ecb`, `trigger:front:n1`) under strict schema >= 6 validation.
pub fn parse_exile_until_nonland_then_cast_5370ee80_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E12ExileUntilNonlandThenCastSpec> {
    parse_strict_object(
        schema_version,
        node,
        "exile_until_nonland_then_cast__5370ee80",
        KEYS_BULKSING03E12EXILEUNTILNONLANDTHENCASTSPEC,
        "exile_until_nonland_then_cast",
    )
}

/// Parses `copy_stack_item` (`55ad6a6b-1c44-4397-86ae-dd9221892b22`, `trigger:front:n2`) under strict schema >= 6 validation.
pub fn parse_copy_stack_item_55ad6a6b_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E13CopyStackItemSpec> {
    parse_strict_object(
        schema_version,
        node,
        "copy_stack_item__55ad6a6b",
        KEYS_BULKSING03E13COPYSTACKITEMSPEC,
        "copy_stack_item",
    )
}

/// Parses `choose_creature_type` (`49f292ab-0533-436b-a309-8bc795b66e5c`, `ability:ab1`) under strict schema >= 6 validation.
pub fn parse_choose_creature_type_49f292ab_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E14ChooseCreatureTypeSpec> {
    parse_strict_object(
        schema_version,
        node,
        "choose_creature_type__49f292ab",
        KEYS_BULKSING03E14CHOOSECREATURETYPESPEC,
        "choose_creature_type",
    )
}

/// Parses `coerced_confession_mill_four_draw_creatures` (`49b84c50-ca0a-4947-8225-ae41aa08e1f1`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_coerced_confession_mill_four_draw_creatures_49b84c50_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E15CoercedConfessionMillFourDrawCreaturesSpec> {
    parse_strict_object(
        schema_version,
        node,
        "coerced_confession_mill_four_draw_creatures__49b84c50",
        KEYS_BULKSING03E15COERCEDCONFESSIONMILLFOURDRAWCREATURESSPEC,
        "coerced_confession_mill_four_draw_creatures",
    )
}

/// Parses `set_types` (`5d47e820-913f-441a-a6cc-37ab3181d79a`, `static:front:n3`) under strict schema >= 6 validation.
pub fn parse_set_types_5d47e820_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E16SetTypesSpec> {
    parse_strict_object(
        schema_version,
        node,
        "set_types__5d47e820",
        KEYS_BULKSING03E16SETTYPESSPEC,
        "set_types",
    )
}

/// Parses `gain_control` (`4c95b2fe-d107-44f9-b877-8bd4799f5a65`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_gain_control_4c95b2fe_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E17GainControlSpec> {
    parse_strict_object(
        schema_version,
        node,
        "gain_control__4c95b2fe",
        KEYS_BULKSING03E17GAINCONTROLSPEC,
        "gain_control",
    )
}

/// Parses `offer_optional_effect` (`485dea0d-2123-4e5c-91a1-25ba73f4f3cf`, `trigger:front:n3`) under strict schema >= 6 validation.
pub fn parse_offer_optional_effect_485dea0d_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E18OfferOptionalEffectSpec> {
    parse_strict_object(
        schema_version,
        node,
        "offer_optional_effect__485dea0d",
        KEYS_BULKSING03E18OFFEROPTIONALEFFECTSPEC,
        "offer_optional_effect",
    )
}

/// Parses `create_damage_redirection` (`50ddbea3-7ef4-4f6a-83c9-0c3ea1dfa3c9`, `trigger:front:n3`) under strict schema >= 6 validation.
pub fn parse_create_damage_redirection_50ddbea3_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E19CreateDamageRedirectionSpec> {
    parse_strict_object(
        schema_version,
        node,
        "create_damage_redirection__50ddbea3",
        KEYS_BULKSING03E19CREATEDAMAGEREDIRECTIONSPEC,
        "create_damage_redirection",
    )
}

/// Parses `counter_unless_pay` (`4682c39e-c21a-4c8b-bc63-9cbac59dc563`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_counter_unless_pay_4682c39e_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E20CounterUnlessPaySpec> {
    parse_strict_object(
        schema_version,
        node,
        "counter_unless_pay__4682c39e",
        KEYS_BULKSING03E20COUNTERUNLESSPAYSPEC,
        "counter_unless_pay",
    )
}

/// Parses `counter_stack_target` (`59c7496b-19a2-478b-b28f-6f153c2458ae`, `ability:ab2`) under strict schema >= 6 validation.
pub fn parse_counter_stack_target_59c7496b_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E21CounterStackTargetSpec> {
    parse_strict_object(
        schema_version,
        node,
        "counter_stack_target__59c7496b",
        KEYS_BULKSING03E21COUNTERSTACKTARGETSPEC,
        "counter_stack_target",
    )
}

/// Parses `counter_stack_target` (`55cc14d0-11ed-444d-884a-cfb692ba632b`, `ability:ab1`) under strict schema >= 6 validation.
pub fn parse_counter_stack_target_55cc14d0_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E22CounterStackTargetSpec> {
    parse_strict_object(
        schema_version,
        node,
        "counter_stack_target__55cc14d0",
        KEYS_BULKSING03E22COUNTERSTACKTARGETSPEC,
        "counter_stack_target",
    )
}

/// Parses `counter_stack_target` (`5d96840e-f9b3-4c86-8f59-f12e5736318f`, `trigger:front:n2`) under strict schema >= 6 validation.
pub fn parse_counter_stack_target_5d96840e_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E23CounterStackTargetSpec> {
    parse_strict_object(
        schema_version,
        node,
        "counter_stack_target__5d96840e",
        KEYS_BULKSING03E23COUNTERSTACKTARGETSPEC,
        "counter_stack_target",
    )
}

/// Parses `create_token` (`4ed9bccf-c655-426e-8192-65beab830fcd`, `ability:ab1`) under strict schema >= 6 validation.
pub fn parse_create_token_4ed9bccf_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E24CreateTokenSpec> {
    parse_strict_object(
        schema_version,
        node,
        "create_token__4ed9bccf",
        KEYS_BULKSING03E24CREATETOKENSPEC,
        "create_token",
    )
}

/// Parses `offer_optional_mana_payment` (`43fbfeec-bcaf-48b8-befe-b7346fec5a3a`, `trigger:front:n1`) under strict schema >= 6 validation.
pub fn parse_offer_optional_mana_payment_43fbfeec_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E25OfferOptionalManaPaymentSpec> {
    parse_strict_object(
        schema_version,
        node,
        "offer_optional_mana_payment__43fbfeec",
        KEYS_BULKSING03E25OFFEROPTIONALMANAPAYMENTSPEC,
        "offer_optional_mana_payment",
    )
}

/// Parses `damage_fixed_set` (`43de944b-e630-45f0-bce4-c66803e8b5c1`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_damage_fixed_set_43de944b_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E26DamageFixedSetSpec> {
    parse_strict_object(
        schema_version,
        node,
        "damage_fixed_set__43de944b",
        KEYS_BULKSING03E26DAMAGEFIXEDSETSPEC,
        "damage_fixed_set",
    )
}

/// Parses `damage` (`5eff8a06-e0d6-435a-a7c0-db9f9d98636a`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_damage_5eff8a06_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E27DamageSpec> {
    parse_strict_object(
        schema_version,
        node,
        "damage__5eff8a06",
        KEYS_BULKSING03E27DAMAGESPEC,
        "damage",
    )
}

/// Parses `damage` (`59f56dd9-cc82-4f0d-a522-0d8ed274fa40`, `ability:ab2`) under strict schema >= 6 validation.
pub fn parse_damage_59f56dd9_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E28DamageSpec> {
    parse_strict_object(
        schema_version,
        node,
        "damage__59f56dd9",
        KEYS_BULKSING03E28DAMAGESPEC,
        "damage",
    )
}

/// Parses `choose_damage_source` (`429368e6-3de1-4a44-a062-86cbbb73e243`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_choose_damage_source_429368e6_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E29ChooseDamageSourceSpec> {
    parse_strict_object(
        schema_version,
        node,
        "choose_damage_source__429368e6",
        KEYS_BULKSING03E29CHOOSEDAMAGESOURCESPEC,
        "choose_damage_source",
    )
}

/// Parses `damage` (`4760bb87-56e9-47eb-b5ec-6fa4dd19156e`, `ability:ab2`) under strict schema >= 6 validation.
pub fn parse_damage_4760bb87_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E30DamageSpec> {
    parse_strict_object(
        schema_version,
        node,
        "damage__4760bb87",
        KEYS_BULKSING03E30DAMAGESPEC,
        "damage",
    )
}

/// Parses `damage_fixed_set` (`4475e9a7-4e94-4965-8e7e-211d40a98217`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_damage_fixed_set_4475e9a7_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E31DamageFixedSetSpec> {
    parse_strict_object(
        schema_version,
        node,
        "damage_fixed_set__4475e9a7",
        KEYS_BULKSING03E31DAMAGEFIXEDSETSPEC,
        "damage_fixed_set",
    )
}

/// Parses `destroy_all` (`457dc141-bc72-42ad-b482-c78183462e34`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_destroy_all_457dc141_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E32DestroyAllSpec> {
    parse_strict_object(
        schema_version,
        node,
        "destroy_all__457dc141",
        KEYS_BULKSING03E32DESTROYALLSPEC,
        "destroy_all",
    )
}

/// Parses `destroy_targets` (`5d936655-8e46-4e30-8f9c-4fa1a4d34a17`, `trigger:front:n2`) under strict schema >= 6 validation.
pub fn parse_destroy_targets_5d936655_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E33DestroyTargetsSpec> {
    parse_strict_object(
        schema_version,
        node,
        "destroy_targets__5d936655",
        KEYS_BULKSING03E33DESTROYTARGETSSPEC,
        "destroy_targets",
    )
}

/// Parses `destroy_targets` (`5f627e45-deee-4a4f-8128-57b0d8ebc553`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_destroy_targets_5f627e45_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E34DestroyTargetsSpec> {
    parse_strict_object(
        schema_version,
        node,
        "destroy_targets__5f627e45",
        KEYS_BULKSING03E34DESTROYTARGETSSPEC,
        "destroy_targets",
    )
}

/// Parses `destroy` (`41d16975-d6c0-4343-bea2-4f360ead9a1c`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_destroy_41d16975_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E35DestroySpec> {
    parse_strict_object(
        schema_version,
        node,
        "destroy__41d16975",
        KEYS_BULKSING03E35DESTROYSPEC,
        "destroy",
    )
}

/// Parses `destroy` (`4927150d-7ff6-4232-b20e-d2ea245ac710`, `ability:ab2`) under strict schema >= 6 validation.
pub fn parse_destroy_4927150d_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E36DestroySpec> {
    parse_strict_object(
        schema_version,
        node,
        "destroy__4927150d",
        KEYS_BULKSING03E36DESTROYSPEC,
        "destroy",
    )
}

/// Parses `destroy` (`42e041c0-ffbc-4bf8-a5aa-f0d14aad7112`, `ability:ab2`) under strict schema >= 6 validation.
pub fn parse_destroy_42e041c0_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E37DestroySpec> {
    parse_strict_object(
        schema_version,
        node,
        "destroy__42e041c0",
        KEYS_BULKSING03E37DESTROYSPEC,
        "destroy",
    )
}

/// Parses `drain_each_opponent` (`5973d8f6-242c-4014-b66e-aa5c78440be7`, `ability:ab2`) under strict schema >= 6 validation.
pub fn parse_drain_each_opponent_5973d8f6_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E38DrainEachOpponentSpec> {
    parse_strict_object(
        schema_version,
        node,
        "drain_each_opponent__5973d8f6",
        KEYS_BULKSING03E38DRAINEACHOPPONENTSPEC,
        "drain_each_opponent",
    )
}

/// Parses `exile_each_library_top_private_free_play` (`5c30a92b-2e88-4e66-b0a5-fa05304136e7`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_exile_each_library_top_private_free_play_5c30a92b_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E39ExileEachLibraryTopPrivateFreePlaySpec> {
    parse_strict_object(
        schema_version,
        node,
        "exile_each_library_top_private_free_play__5c30a92b",
        KEYS_BULKSING03E39EXILEEACHLIBRARYTOPPRIVATEFREEPLAYSPEC,
        "exile_each_library_top_private_free_play",
    )
}

/// Parses `choose_objects` (`470ec98e-120c-446d-ade6-7d80aa836b55`, `ability:ab2`) under strict schema >= 6 validation.
pub fn parse_choose_objects_470ec98e_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E40ChooseObjectsSpec> {
    parse_strict_object(
        schema_version,
        node,
        "choose_objects__470ec98e",
        KEYS_BULKSING03E40CHOOSEOBJECTSSPEC,
        "choose_objects",
    )
}

/// Parses `place_player_counters` (`4306a9e5-6845-4fd4-96ad-8888147612aa`, `spell:front`) under strict schema >= 6 validation.
pub fn parse_place_player_counters_4306a9e5_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E41PlacePlayerCountersSpec> {
    parse_strict_object(
        schema_version,
        node,
        "place_player_counters__4306a9e5",
        KEYS_BULKSING03E41PLACEPLAYERCOUNTERSSPEC,
        "place_player_counters",
    )
}

/// Parses `destroy_targets` (`45866598-4ee4-46b6-ade2-ffcdbe98e58f`, `trigger:front:n2`) under strict schema >= 6 validation.
pub fn parse_destroy_targets_45866598_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E42DestroyTargetsSpec> {
    parse_strict_object(
        schema_version,
        node,
        "destroy_targets__45866598",
        KEYS_BULKSING03E42DESTROYTARGETSSPEC,
        "destroy_targets",
    )
}

/// Parses `surveil` (`4ec84bb3-796a-4074-ac9a-1bd277158896`, `trigger:front:n3`) under strict schema >= 6 validation.
pub fn parse_surveil_4ec84bb3_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E43SurveilSpec> {
    parse_strict_object(
        schema_version,
        node,
        "surveil__4ec84bb3",
        KEYS_BULKSING03E43SURVEILSPEC,
        "surveil",
    )
}

/// Parses `put_counters_on_grouped_targets` (`44b90948-e85a-4f69-a9e2-aba63775ba40`, `trigger:front:n1`) under strict schema >= 6 validation.
pub fn parse_put_counters_on_grouped_targets_44b90948_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E44PutCountersOnGroupedTargetsSpec> {
    parse_strict_object(
        schema_version,
        node,
        "put_counters_on_grouped_targets__44b90948",
        KEYS_BULKSING03E44PUTCOUNTERSONGROUPEDTARGETSSPEC,
        "put_counters_on_grouped_targets",
    )
}

/// Parses `mysterious_stranger_exile` (`4cd2e1c2-5f14-4ac9-9c88-899af6ad9f80`, `trigger:front:n2`) under strict schema >= 6 validation.
pub fn parse_mysterious_stranger_exile_4cd2e1c2_spec(schema_version: u16, node: &Value) -> LoweringResult<BulkSing03E45MysteriousStrangerExileSpec> {
    parse_strict_object(
        schema_version,
        node,
        "mysterious_stranger_exile__4cd2e1c2",
        KEYS_BULKSING03E45MYSTERIOUSSTRANGEREXILESPEC,
        "mysterious_stranger_exile",
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_group_01_to_05() {
        let n01 = json!({
          "amount": "differently_named_artifact_tokens",
          "op": "fixed_bolster",
          "player": "$controller"
        });
        let s01 = parse_fixed_bolster_spec(6, &n01).expect("fixed_bolster");
        assert_eq!(s01.op, "fixed_bolster");
        let n02 = json!({
          "look_count": 6,
          "op": "for_the_ancestors_choose_and_look",
          "player": "$controller"
        });
        let s02 = parse_for_the_ancestors_choose_and_look_spec(6, &n02).expect("for_the_ancestors_choose_and_look");
        assert_eq!(s02.op, "for_the_ancestors_choose_and_look");
        let n03 = json!({
          "op": "grant_turn_creature_target_prohibition",
          "player": "$controller",
          "schema_version": 1
        });
        let s03 = parse_grant_turn_creature_target_prohibition_spec(6, &n03).expect("grant_turn_creature_target_prohibition");
        assert_eq!(s03.op, "grant_turn_creature_target_prohibition");
        let n04 = json!({
          "designation": "night",
          "op": "set_day_night"
        });
        let s04 = parse_set_day_night_spec(6, &n04).expect("set_day_night");
        assert_eq!(s04.op, "set_day_night");
        let n05 = json!({
          "op": "sphinx_bone_wand_charge_counter_burn",
          "player": "$controller",
          "version": 1
        });
        let s05 = parse_sphinx_bone_wand_charge_counter_burn_spec(6, &n05).expect("sphinx_bone_wand_charge_counter_burn");
        assert_eq!(s05.op, "sphinx_bone_wand_charge_counter_burn");
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = json!({
          "may_choose_new_targets": true,
          "op": "unbound_flourishing_copy_x_object",
          "unbound_flourishing_copy_version": 1
        });
        let s06 = parse_unbound_flourishing_copy_x_object_spec(6, &n06).expect("unbound_flourishing_copy_x_object");
        assert_eq!(s06.op, "unbound_flourishing_copy_x_object");
        let n07 = json!({
          "card": "$target.0",
          "op": "untap"
        });
        let s07 = parse_untap_4dc5726e_spec(6, &n07).expect("untap__4dc5726e");
        assert_eq!(s07.op, "untap");
        let n08 = json!({
          "actor": "$controller",
          "count": {
            "fallback_count": 2,
            "kind": "alternative_discard_count",
            "qualifying_queries": [
              {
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
                "token": false,
                "types_all": [],
                "types_any": [
                  "artifact"
                ],
                "zones": [
                  "hand"
                ]
              }
            ],
            "schema_version": 1
          },
          "hidden": true,
          "op": "choose_cards_apnap",
          "players": [
            "$target.0"
          ],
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
            "types_all": [],
            "types_any": [],
            "zones": [
              "hand"
            ]
          },
          "prompt": "Choose the required card(s) to discard.",
          "target": "$target.0",
          "then": "discard",
          "zone": "hand"
        });
        let s08 = parse_choose_cards_apnap_484eeb13_spec(6, &n08).expect("choose_cards_apnap__484eeb13");
        assert_eq!(s08.op, "choose_cards_apnap");
        let n09 = json!({
          "announced_top_order": 1,
          "count": {
            "coefficient": 1,
            "kind": "cast_x_effect_amount",
            "schema_version": 1
          },
          "op": "order_library_top",
          "player": "$controller"
        });
        let s09 = parse_order_library_top_517b702a_spec(6, &n09).expect("order_library_top__517b702a");
        assert_eq!(s09.op, "order_library_top");
        let n10 = json!({
          "amount": {
            "coefficient": 1,
            "kind": "cast_x_effect_amount",
            "schema_version": 1
          },
          "op": "damage",
          "source": "$source",
          "target": "$target.0"
        });
        let s10 = parse_damage_4a59d86e_spec(6, &n10).expect("damage__4a59d86e");
        assert_eq!(s10.op, "damage");
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = json!({
          "count": 1,
          "op": "draw",
          "player": "$controller",
          "private": true
        });
        let s11 = parse_draw_566eafea_spec(6, &n11).expect("draw__566eafea");
        assert_eq!(s11.op, "draw");
        let n12 = json!({
          "nonland_cast_limit": 8,
          "op": "exile_until_nonland_then_cast",
          "player": "$controller",
          "schema_version": 2
        });
        let s12 = parse_exile_until_nonland_then_cast_5370ee80_spec(6, &n12).expect("exile_until_nonland_then_cast__5370ee80");
        assert_eq!(s12.op, "exile_until_nonland_then_cast");
        let n13 = json!({
          "copy_source": "$context.event_spell_copy_source",
          "fixed_source_cast_copy_version": 1,
          "op": "copy_stack_item",
          "stack": "$context.stack"
        });
        let s13 = parse_copy_stack_item_55ad6a6b_spec(6, &n13).expect("copy_stack_item__55ad6a6b");
        assert_eq!(s13.op, "copy_stack_item");
        let n14 = json!({
          "chosen_creature_type_result": {
            "result": "reveal_until_entry",
            "schema_version": 1
          },
          "op": "choose_creature_type"
        });
        let s14 = parse_choose_creature_type_49f292ab_spec(6, &n14).expect("choose_creature_type__49f292ab");
        assert_eq!(s14.op, "choose_creature_type");
        let n15 = json!({
          "op": "coerced_confession_mill_four_draw_creatures",
          "player": "$controller",
          "version": 1
        });
        let s15 = parse_coerced_confession_mill_four_draw_creatures_49b84c50_spec(6, &n15).expect("coerced_confession_mill_four_draw_creatures__49b84c50");
        assert_eq!(s15.op, "coerced_confession_mill_four_draw_creatures");
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = json!({
          "field": "card_types",
          "op": "set_types",
          "values": [
            "Artifact"
          ]
        });
        let s16 = parse_set_types_5d47e820_spec(6, &n16).expect("set_types__5d47e820");
        assert_eq!(s16.op, "set_types");
        let n17 = json!({
          "card": "$target.0",
          "controller": "$controller",
          "duration": "zone_object",
          "op": "gain_control",
          "source": "$source"
        });
        let s17 = parse_gain_control_4c95b2fe_spec(6, &n17).expect("gain_control__4c95b2fe");
        assert_eq!(s17.op, "gain_control");
        let n18 = json!({
          "effects": [
            {
              "count": 1,
              "op": "draw",
              "player": "$controller",
              "private": true
            },
            {
              "actor": "$controller",
              "count": 1,
              "hidden": true,
              "op": "choose_cards_apnap",
              "players": [
                "$controller"
              ],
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
                "types_all": [],
                "types_any": [],
                "zones": [
                  "hand"
                ]
              },
              "prompt": "Choose the required cards to discard.",
              "then": "discard",
              "zone": "hand"
            }
          ],
          "grouped_combat_opponent_draw_discard": 1,
          "op": "offer_optional_effect",
          "player": "$controller"
        });
        let s18 = parse_offer_optional_effect_485dea0d_spec(6, &n18).expect("offer_optional_effect__485dea0d");
        assert_eq!(s18.op, "offer_optional_effect");
        let n19 = json!({
          "consume_on_application": false,
          "controller_damage_redirection": "enchanted_creature",
          "destination": {
            "kind": "source_attachment",
            "relation": "enchanted_object",
            "required_card_type": "creature",
            "schema_version": 2
          },
          "op": "create_damage_redirection",
          "source": "$source"
        });
        let s19 = parse_create_damage_redirection_50ddbea3_spec(6, &n19).expect("create_damage_redirection__50ddbea3");
        assert_eq!(s19.op, "create_damage_redirection");
        let n20 = json!({
          "cost": {
            "B": 0,
            "C": 0,
            "G": 0,
            "GENERIC": {
              "coefficient": 1,
              "kind": "cast_x_effect_amount",
              "schema_version": 1
            },
            "R": 0,
            "U": 0,
            "W": 0
          },
          "counter_payment_followup": {
            "effect": {
              "amount": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
              },
              "op": "damage",
              "source": "$source",
              "target": "$target.current_controller.0"
            },
            "mechanic_ids": [
              "cr-120-damage",
              "cr-115-targets"
            ],
            "when": "always"
          },
          "op": "counter_unless_pay",
          "player": "$target.current_controller.0",
          "schema_version": 5,
          "stack": "$target.0"
        });
        let s20 = parse_counter_unless_pay_4682c39e_spec(6, &n20).expect("counter_unless_pay__4682c39e");
        assert_eq!(s20.op, "counter_unless_pay");
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = json!({
          "op": "counter_stack_target",
          "stack": "$target.0"
        });
        let s21 = parse_counter_stack_target_59c7496b_spec(6, &n21).expect("counter_stack_target__59c7496b");
        assert_eq!(s21.op, "counter_stack_target");
        let n22 = json!({
          "op": "counter_stack_target",
          "stack": "$target.0"
        });
        let s22 = parse_counter_stack_target_55cc14d0_spec(6, &n22).expect("counter_stack_target__55cc14d0");
        assert_eq!(s22.op, "counter_stack_target");
        let n23 = json!({
          "op": "counter_stack_target",
          "stack": "$target.0"
        });
        let s23 = parse_counter_stack_target_5d96840e_spec(6, &n23).expect("counter_stack_target__5d96840e");
        assert_eq!(s23.op, "counter_stack_target");
        let n24 = json!({
          "characteristics": {
            "ability_fragments": [
              {
                "kind": "granted_triggered",
                "value": {
                  "ability_id": "trigger:front:n1:granted:token:1",
                  "event": "creature.dies.self",
                  "label": "When this token dies, target creature gets -1/-1 until end of turn.",
                  "schema_version": 1,
                  "semantic_key": "4ed9bccf-c655-426e-8192-65beab830fcd:trigger:front:n1:granted:token:1"
                }
              }
            ],
            "colors": [
              "B"
            ],
            "literal_token_name_version": 1,
            "power": "1",
            "toughness": "1",
            "type_line": "Token Creature — Zombie Goblin"
          },
          "controller": "$controller",
          "name": "Festering Goblin",
          "op": "create_token",
          "quantity": 1
        });
        let s24 = parse_create_token_4ed9bccf_spec(6, &n24).expect("create_token__4ed9bccf");
        assert_eq!(s24.op, "create_token");
        let n25 = json!({
          "op": "offer_optional_mana_payment",
          "player": "$controller",
          "schema_version": 11,
          "source": "$source.zone_object",
          "upkeep_graveyard_library_cost": {
            "schema_version": 1,
            "unit_size": 2
          }
        });
        let s25 = parse_offer_optional_mana_payment_43fbfeec_spec(6, &n25).expect("offer_optional_mana_payment__43fbfeec");
        assert_eq!(s25.op, "offer_optional_mana_payment");
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = json!({
          "op": "damage_fixed_set",
          "rolled_creature_damage_table": 1,
          "source": "$source"
        });
        let s26 = parse_damage_fixed_set_43de944b_spec(6, &n26).expect("damage_fixed_set__43de944b");
        assert_eq!(s26.op, "damage_fixed_set");
        let n27 = json!({
          "amount": {
            "coefficient": 1,
            "kind": "cast_x_effect_amount",
            "schema_version": 1
          },
          "announced_x_damage_counter_and_prevention_version": 1,
          "op": "damage",
          "source": "$source",
          "target": "$target.0"
        });
        let s27 = parse_damage_5eff8a06_spec(6, &n27).expect("damage__5eff8a06");
        assert_eq!(s27.op, "damage");
        let n28 = json!({
          "amount": 3,
          "op": "damage",
          "source": "$source",
          "target": "$target.0"
        });
        let s28 = parse_damage_59f56dd9_spec(6, &n28).expect("damage__59f56dd9");
        assert_eq!(s28.op, "damage");
        let n29 = json!({
          "op": "choose_damage_source",
          "prompt": "Choose the source whose damage will be prevented.",
          "shield": {
            "duration": "until_end_of_turn",
            "mode": "next_instance",
            "op": "create_damage_prevention_shield",
            "source": "$source",
            "subject": "$controller",
            "triggered_ability": {
              "label": "When damage is prevented this way",
              "results": [
                {
                  "fixed_amount": 0,
                  "kind": "deal_damage",
                  "per_prevented": 1,
                  "recipient_kind": "prevented_source_controller",
                  "source": "$source"
                },
                {
                  "fixed_amount": 0,
                  "kind": "draw_cards",
                  "per_prevented": 1,
                  "player": "$controller",
                  "private": true
                }
              ],
              "source": "$source",
              "target_schema": {}
            }
          },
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
              "battlefield",
              "command",
              "exile",
              "graveyard",
              "stack"
            ]
          }
        });
        let s29 = parse_choose_damage_source_429368e6_spec(6, &n29).expect("choose_damage_source__429368e6");
        assert_eq!(s29.op, "choose_damage_source");
        let n30 = json!({
          "amount": 2,
          "op": "damage",
          "random_activation_target_version": 1,
          "source": "$source",
          "target": "$target.0"
        });
        let s30 = parse_damage_4760bb87_spec(6, &n30).expect("damage__4760bb87");
        assert_eq!(s30.op, "damage");
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = json!({
          "amount": {
            "coefficient": 1,
            "kind": "cast_x_effect_amount",
            "schema_version": 1
          },
          "op": "damage_fixed_set",
          "source": "$source",
          "target_and_controlled_creatures_version": 1
        });
        let s31 = parse_damage_fixed_set_4475e9a7_spec(6, &n31).expect("damage_fixed_set__4475e9a7");
        assert_eq!(s31.op, "damage_fixed_set");
        let n32 = json!({
          "op": "destroy_all",
          "set": {
            "controller_relation": "any",
            "exclude_source": false,
            "mana_value_filter": {
              "comparison": "at_most",
              "schema_version": 1,
              "value": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
              }
            },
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
            "target_controller": null
          },
          "source": "$source"
        });
        let s32 = parse_destroy_all_457dc141_spec(6, &n32).expect("destroy_all__457dc141");
        assert_eq!(s32.op, "destroy_all");
        let n33 = json!({
          "cards": "$targets",
          "maximum_targets": 1,
          "op": "destroy_targets"
        });
        let s33 = parse_destroy_targets_5d936655_spec(6, &n33).expect("destroy_targets__5d936655");
        assert_eq!(s33.op, "destroy_targets");
        let n34 = json!({
          "cards": "$targets",
          "maximum_targets": 2,
          "op": "destroy_targets"
        });
        let s34 = parse_destroy_targets_5f627e45_spec(6, &n34).expect("destroy_targets__5f627e45");
        assert_eq!(s34.op, "destroy_targets");
        let n35 = json!({
          "card": "$target.0",
          "followup": {
            "kind": "target_controller_shared_type_library",
            "schema_version": 1
          },
          "op": "destroy"
        });
        let s35 = parse_destroy_41d16975_spec(6, &n35).expect("destroy__41d16975");
        assert_eq!(s35.op, "destroy");
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = json!({
          "card": "$target.0",
          "op": "destroy"
        });
        let s36 = parse_destroy_4927150d_spec(6, &n36).expect("destroy__4927150d");
        assert_eq!(s36.op, "destroy");
        let n37 = json!({
          "card": "$target.0",
          "op": "destroy"
        });
        let s37 = parse_destroy_42e041c0_spec(6, &n37).expect("destroy__42e041c0");
        assert_eq!(s37.op, "destroy");
        let n38 = json!({
          "amount": 2,
          "op": "drain_each_opponent"
        });
        let s38 = parse_drain_each_opponent_5973d8f6_spec(6, &n38).expect("drain_each_opponent__5973d8f6");
        assert_eq!(s38.op, "drain_each_opponent");
        let n39 = json!({
          "op": "exile_each_library_top_private_free_play",
          "player": "$controller",
          "schema_version": 1
        });
        let s39 = parse_exile_each_library_top_private_free_play_5c30a92b_spec(6, &n39).expect("exile_each_library_top_private_free_play__5c30a92b");
        assert_eq!(s39.op, "exile_each_library_top_private_free_play");
        let n40 = json!({
          "op": "choose_objects",
          "player": "$controller",
          "revealed_library_cast_by_mana_value": 3
        });
        let s40 = parse_choose_objects_470ec98e_spec(6, &n40).expect("choose_objects__470ec98e");
        assert_eq!(s40.op, "choose_objects");
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = json!({
          "amount": 2,
          "counter": "energy",
          "op": "place_player_counters",
          "source": "$source",
          "subjects": "controller"
        });
        let s41 = parse_place_player_counters_4306a9e5_spec(6, &n41).expect("place_player_counters__4306a9e5");
        assert_eq!(s41.op, "place_player_counters");
        let n42 = json!({
          "cards": "$target_group.clause_0",
          "maximum_targets": 1,
          "op": "destroy_targets"
        });
        let s42 = parse_destroy_targets_45866598_spec(6, &n42).expect("destroy_targets__45866598");
        assert_eq!(s42.op, "destroy_targets");
        let n43 = json!({
          "count": 4,
          "op": "surveil",
          "player": "$controller",
          "surveil_return_version": 1
        });
        let s43 = parse_surveil_4ec84bb3_spec(6, &n43).expect("surveil__4ec84bb3");
        assert_eq!(s43.op, "surveil");
        let n44 = json!({
          "etb_grouped_target_counters_version": 1,
          "groups": [
            {
              "amount": 1,
              "counter_name": "+1/+1",
              "group_id": "creatures",
              "target_type": "creature"
            },
            {
              "amount": 1,
              "counter_name": "charge",
              "group_id": "artifacts",
              "target_type": "artifact"
            }
          ],
          "op": "put_counters_on_grouped_targets"
        });
        let s44 = parse_put_counters_on_grouped_targets_44b90948_spec(6, &n44).expect("put_counters_on_grouped_targets__44b90948");
        assert_eq!(s44.op, "put_counters_on_grouped_targets");
        let n45 = json!({
          "op": "mysterious_stranger_exile",
          "player": "$controller",
          "schema_version": 1
        });
        let s45 = parse_mysterious_stranger_exile_4cd2e1c2_spec(6, &n45).expect("mysterious_stranger_exile__4cd2e1c2");
        assert_eq!(s45.op, "mysterious_stranger_exile");
    }

    #[test]
    fn rejects_legacy_schema_and_unknown_keys() {
        let valid = json!({
          "amount": "differently_named_artifact_tokens",
          "op": "fixed_bolster",
          "player": "$controller"
        });
        assert!(parse_fixed_bolster_spec(5, &valid).is_err());
        let extra = json!({
          "__unexpected_extra_field": true,
          "amount": "differently_named_artifact_tokens",
          "op": "fixed_bolster",
          "player": "$controller"
        });
        assert!(parse_fixed_bolster_spec(6, &extra).is_err());
    }
}
