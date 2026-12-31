//! W8_HOOKLIST:
//! Additive Wave 8 Batch 2C zero-compile submodule for schema-v6 `permanent.enter.self`
//! and `spell.cast` trigger qualifiers (326 commander-legal cards from W8-4 audit).
//!
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```rust,ignore
//!    pub mod w8_trig_enter_cast;
//!    ```
//!
//! 2. `rust/rules-runtime/src/game/lowering/triggers.rs` (inside `lower_entry_trigger_extension`,
//!    for `ability.event == "permanent.enter.self"`, before the `COVERAGE_INTERVENING` early return):
//!    ```rust,ignore
//!    if schema_version >= 6 && ability.event == "permanent.enter.self" {
//!        if let Some(spec) =
//!            super::w8_trig_enter_cast::lower_enter_self_qualifier(schema_version, ability)?
//!        {
//!            // Wire `spec` into the extended Timing::Zone { transition: ZoneTiming::Enter,
//!            // subject: SubjectRelation::Source, .. } / InterveningCondition representation.
//!        }
//!    }
//!    ```
//!
//! 3. `rust/rules-runtime/src/game/lowering/triggers.rs` (inside `lower_v6_event_subscription`
//!    under `"spell.cast"`, after `lower_spell_cast_subscription` returns `Ok(None)`):
//!    ```rust,ignore
//!    if schema_version >= 6 && ability.event == "spell.cast" {
//!        if let Some(spec) =
//!            super::w8_trig_enter_cast::lower_spell_cast_qualifier(schema_version, ability)?
//!        {
//!            // Wire `spec` into the extended Timing::SpellCast / TriggerEvent::SpellCastObserved
//!            // representation while preserving existing TriggerEvent::SpellCast fast paths.
//!        }
//!    }
//!    ```
//!
//! 4. Unified optional dispatcher:
//!    ```rust,ignore
//!    if let Some(spec) = super::w8_trig_enter_cast::lower_enter_or_cast_trigger(schema_version, ability)? {
//!        // Dispatch EnterOrCastTriggerSpec::{EnterSelf, SpellCast}.
//!    }
//!    ```
//!
//! Strictly additive & zero-compile: does not modify any existing file or enum.
//! All matchers require `schema_version >= 6`, enforce exact JSON typing (never conflating
//! integers with booleans), preserve every clause losslessly, and fail closed (`Err`) on
//! malformed or unsupported variants of recognized envelopes.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_json_eq, exact_nonempty_str,
    exact_str, exact_str_list, exact_u32, has_exact_keys,
};
use super::input::AbilityIR;
use super::predicates::{parse_card_type, parse_color, parse_keyword, parse_zone};
use super::quantities::lower_public_query;
use crate::game::artifacts::object_predicate::SeatRelation;
use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity};
use crate::game::artifacts::trigger::PlayerRelation;
use crate::game::artifacts::{CardType, Keyword, ManaColor};
use crate::game::state::Zone;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const MAX_AST_DEPTH: u8 = 8;
const COVERAGE_BATCH: &str = "one_or_more_event_batch";
const COVERAGE_PUBLIC_STATE_INTERVENING: &str = "fixed_public_state_intervening_condition";
const RAVENOUS_THRESHOLD_X: u32 = 5;

const PUBLIC_FACT_KEYS: &[&str] = &[
    "kind",
    "amount",
    "counter_name",
    "predicate",
    "quantity",
    "schema_version",
    "fact",
    "fact_parameter",
];

const QUERY_CONDITION_KEYS: &[&str] = &[
    "kind",
    "amount",
    "counter_name",
    "predicate",
    "quantity",
    "schema_version",
];

const ANY_CONDITION_KEYS: &[&str] = &[
    "kind",
    "amount",
    "counter_name",
    "schema_version",
    "terms",
];

const QUALIFIED_CAST_V1_KEYS: &[&str] = &["field", "op", "query", "schema_version", "value"];
const QUALIFIED_CAST_V2_KEYS: &[&str] = &[
    "field",
    "minimum_colors",
    "op",
    "query",
    "schema_version",
    "value",
];

const QUALIFIED_QUERY_V1_KEYS: &[&str] = &[
    "event",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];
const QUALIFIED_QUERY_V2_KEYS: &[&str] = &[
    "event",
    "excluded_types",
    "origin",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];

const SOURCE_MATCHES_QUERY_PREDICATE_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_subtypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "state_predicate",
    "subtypes_all",
    "subtypes_any",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

const STATE_PREDICATE_KEYS: &[&str] = &[
    "counter_name",
    "entered_this_turn",
    "minimum_counter_count",
    "tapped",
];

// ---------------------------------------------------------------------------
// Unified entry point & typed specs
// ---------------------------------------------------------------------------

/// Top-level typed trigger spec produced by Batch 2C lowering.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "trigger_kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum EnterOrCastTriggerSpec {
    EnterSelf(EnterSelfTriggerSpec),
    SpellCast(SpellCastTriggerSpec),
}

/// Complete typed spec for a qualified `permanent.enter.self` trigger.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EnterSelfTriggerSpec {
    pub qualifier: EnterSelfQualifierSpec,
    /// True when the source ability carries `fixed_public_state_intervening_condition`.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub intervening: bool,
    /// True when the ability declares a target schema (preserved so callers do not drop targets).
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub has_targets: bool,
}

/// Strictly typed qualifiers for `permanent.enter.self`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum EnterSelfQualifierSpec {
    /// `fixed_public_state_condition` wrapping `public_fact_at_least` (raid, revolt, morbid,
    /// opponent lost life, land/life/creature metric comparison, delirium, etc.).
    PublicFactAtLeast {
        fact: EnterSelfPublicFact,
        amount: u32,
    },
    /// `from == "graveyard"` (CR 400.7 / Triarch Praetorian, Canoptek Tomb Sentinel, etc.).
    EnteredFromZone { zone: Zone },
    /// Standalone `query_count_at_least` targeting `QueryDomain::Graveyard`.
    GraveyardCountAtLeast {
        quantity: QueryQuantity,
        minimum: i32,
    },
    /// `kind: "any"` disjunction of `query_count_at_least` clauses including at least one
    /// graveyard count clause (e.g. *Desert's Hold*, *Sand Strangler*, *Unquenchable Thirst*).
    AnyZoneCountAtLeast { terms: Vec<ZoneCountClause> },
    /// `tribute_unpaid contains_any ["tribute"]` (CR 702.104).
    TributeUnpaid,
    /// `ravenous_entry_x_at_least == true` (CR 702.156a: X is 5 or more).
    RavenousXAtLeastThreshold { minimum_x: u32 },
    /// `declared_cast_cost_instances contains_any ["front:bargain:1"]` (CR 702.166).
    DeclaredCastCostPaid { instances: Vec<String> },
    /// `gift_cost_paid` truthy (CR 702.174).
    GiftCostPaid,
    /// `variable_kicker_paid_entry == true` (CR 702.33 / Kangee, Verdeloth).
    VariableKickerPaid,
}

/// Closed enum of `public_fact_at_least` facts observed on `permanent.enter.self`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "fact", rename_all = "snake_case", deny_unknown_fields)]
pub enum EnterSelfPublicFact {
    /// Raid: controller attacked with a creature this turn (*Nightsquad Commando*).
    ControllerAttackedThisTurn,
    /// Revolt: a permanent controller controlled left the battlefield this turn (*Airdrop Aeronauts*).
    ControllerPermanentLeftThisTurn,
    /// Morbid: a creature died this turn (*Ulvenwald Bear*).
    AnyCreatureDiedThisTurn,
    /// An opponent lost life this turn (*Bloodtithe Collector*, *Vampire Socialite*).
    OpponentLostLifeThisTurn,
    /// An opponent controls more lands / has more life / controls more creatures
    /// (*Scouting Hawk*, *Claim Jumper*, *Linvala, the Preserver*).
    OpponentHasGreaterMetric { metric: GreaterMetricKind },
    /// Controller's life total is less than their starting life total (*Resolute Archangel*).
    ControllerBelowStartingLife,
    /// Controller gained life this turn (*Courier Bat*).
    ControllerLifeGainedThisTurn,
    /// Delirium: distinct card types among cards in controller's graveyard (*Ishkanah, Grafwidow*).
    ControllerGraveyardDistinctCardTypes,
    /// Greatest number of creatures controller controls sharing a creature type (*Littjara Kinseekers*).
    ControllerLargestCreatureTypeGroup,
    /// Controller has not completed the named dungeon (*Acererak the Archlich*).
    ControllerHasNotCompletedNamedDungeon { dungeon: NamedDungeon },
}

/// Metric parameter for `opponent_has_greater_metric`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GreaterMetricKind {
    LandCount,
    Life,
    CreatureCount,
}

/// Closed dungeon parameter for `controller_has_not_completed_named_dungeon`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum NamedDungeon {
    Tomb,
}

/// Single `query_count_at_least` term inside `EnterSelfQualifierSpec::AnyZoneCountAtLeast`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneCountClause {
    pub quantity: QueryQuantity,
    pub minimum: i32,
}

/// Subject filter for `spell.cast` (`card == $source.ref` vs any spell).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SpellCastSubject {
    #[default]
    Any,
    /// `card == $source.ref` (e.g. *Sowing Mycospawn* kicked cast trigger).
    Source,
}

/// Controller relation on `spell.cast`, supporting `$source.owner` (*Poxwalkers*).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SpellCasterRelation {
    #[default]
    Any,
    Controller,
    Opponent,
    /// `controller == $source.owner` (*Poxwalkers*).
    SourceOwner,
}

/// Relation of spell caster to `$active_player` (*Glademuse*, *Scytheclaw Raptor*, *Council of Four*).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivePlayerRelation {
    IsActivePlayer,
    NotActivePlayer,
}

/// Spell origin zone qualification (`from == Z`, `from != Z`, or *The Lost and the Damned*).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum SpellOriginFilter {
    /// `from == zone` (e.g. `exile`, `library`, `graveyard`, `hand`).
    Eq { zone: Zone },
    /// `from != zone` (paradox triggers: `from != "hand"`).
    Ne { zone: Zone },
    /// `from` truthy AND (`from != "hand"` OR (`owner` truthy AND `owner != $source.controller`))
    /// (*The Lost and the Damned*).
    NotFromHandOrNotOwnedByController,
}

/// Closed supertype filter for `spell.cast` (`supertypes contains_any [...]`).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SpellSupertype {
    Basic,
    Legendary,
    Snow,
    World,
    Ongoing,
}

/// `creature_target_controllers` filter for `spell.cast`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CreatureTargetControllerFilter {
    /// `creature_target_controllers count_gte N` (N >= 1; e.g. *Inkling Mascot*, *Hawkeye*).
    CountAtLeast { minimum: u32 },
    /// `creature_target_controllers contains_any [...]` (e.g. *Season of Growth*, *Mockingbird*).
    ContainsAny { controllers: Vec<PlayerRelation> },
}

/// `qualified_spell_cast_number` history query filter.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QualifiedSpellHistoryQuery {
    pub relation: PlayerRelation,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_all: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_any: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub excluded_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub origin: Option<Zone>,
}

/// `qualified_spell_cast_number == N` (or negated `!(... == N)` for *Ichneumon Druid*).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QualifiedSpellCastNumberSpec {
    pub ordinal: u32,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub negated: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub minimum_colors: Option<u8>,
    pub query: QualifiedSpellHistoryQuery,
}

/// Source entry-designation annotation filter (`Prism Ring`, `Door of Destinies`, etc.).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceChosenAnnotationFilter {
    /// `source_annotation.chosen_color in $context.colors`.
    ChosenColorInSpellColors,
    /// `source_annotation.chosen_creature_type in $context.subtypes`.
    ChosenCreatureTypeInSpellSubtypes,
}

/// Complete typed spec for a Batch 2C `spell.cast` trigger.
///
/// Always carries at least one Batch 2C qualifier (origin, creature_target_controllers,
/// qualified_spell_cast_number, chosen annotation, kicked, has_x_cost, or active_player).
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpellCastTriggerSpec {
    #[serde(default)]
    pub subject: SpellCastSubject,
    #[serde(default)]
    pub caster: SpellCasterRelation,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub caster_excluded_controller: Option<PlayerRelation>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub active_player_relation: Option<ActivePlayerRelation>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub origin: Option<SpellOriginFilter>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub physical_card: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub owner: Option<SeatRelation>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub creature_target_controllers: Option<CreatureTargetControllerFilter>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub qualified_spell_cast_number: Option<QualifiedSpellCastNumberSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub caster_spell_number: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub chosen_annotation: Option<SourceChosenAnnotationFilter>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub kicked: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub has_x_cost: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub x_cost_spell_number: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_tapped_required: Option<bool>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_any: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub excluded_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub supertypes_any: Vec<SpellSupertype>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes_any: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colors_any: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords_any: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub has_targets: bool,
}

impl SpellCastTriggerSpec {
    /// Returns true if this spec contains at least one Batch 2C qualifier.
    pub fn has_batch_2c_qualifier(&self) -> bool {
        self.origin.is_some()
            || self.creature_target_controllers.is_some()
            || self.qualified_spell_cast_number.is_some()
            || self.chosen_annotation.is_some()
            || self.kicked.is_some()
            || self.has_x_cost.is_some()
            || self.x_cost_spell_number.is_some()
            || self.active_player_relation.is_some()
    }
}

// ---------------------------------------------------------------------------
// Public lowering entry points
// ---------------------------------------------------------------------------

/// Unified dispatcher for Batch 2C `permanent.enter.self` and `spell.cast` triggers.
///
/// Returns `Ok(None)` when `schema_version < 6` or when the ability does not belong
/// to any Batch 2C trigger shape. Fails closed with `Err` on malformed envelopes.
pub fn lower_enter_or_cast_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<EnterOrCastTriggerSpec>> {
    if schema_version < 6 {
        return Ok(None);
    }
    match ability.event.as_str() {
        "permanent.enter.self" => {
            lower_enter_self_qualifier(schema_version, ability).map(|opt| opt.map(EnterOrCastTriggerSpec::EnterSelf))
        }
        "spell.cast" => {
            lower_spell_cast_qualifier(schema_version, ability).map(|opt| opt.map(EnterOrCastTriggerSpec::SpellCast))
        }
        _ => Ok(None),
    }
}

/// Lower a schema-v6 `permanent.enter.self` trigger qualifier.
///
/// Handles:
/// - `fixed_public_state_condition` with `public_fact_at_least` (raid, revolt, morbid,
///   opponent_lost_life, opponent_has_greater_metric, below_starting_life, life_gained,
///   graveyard_distinct_card_types, largest_creature_type_group, named_dungeon)
/// - `from == "graveyard"`
/// - `query_count_at_least` over `QueryDomain::Graveyard` and `any` disjunctions containing
///   a graveyard count clause
/// - `tribute_unpaid contains_any ["tribute"]`
/// - `ravenous_entry_x_at_least == true`
/// - `declared_cast_cost_instances contains_any ["front:bargain:1"]`
/// - `gift_cost_paid` truthy
/// - `variable_kicker_paid_entry == true`
pub fn lower_enter_self_qualifier(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<EnterSelfTriggerSpec>> {
    if schema_version < 6
        || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield"
        || ability.has_coverage(COVERAGE_BATCH)
        || non_null_opt(&ability.trigger_limit).is_some()
    {
        return Ok(None);
    }
    let Some(condition) = non_null_opt(&ability.event_condition) else {
        return Ok(None);
    };
    let Some(map) = condition.as_object() else {
        return Ok(None);
    };
    let has_targets = non_null_opt(&ability.target_schema).is_some();
    let intervening = ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING);

    // Simple field atoms on permanent.enter.self.
    let field = map.get("field").and_then(Value::as_str);
    let qualifier = match field {
        Some("from") => {
            let op = map.get("op").and_then(Value::as_str);
            if op != Some("eq") {
                return Err(LoweringError::native(
                    "permanent.enter.self `from` qualifier requires op == `eq`",
                ));
            }
            let zone_name = exact_nonempty_str(
                map.get("value").ok_or_else(|| {
                    LoweringError::native("permanent.enter.self `from` qualifier missing value")
                })?,
                "condition.value",
            )?;
            let zone = parse_zone(zone_name)?;
            if zone != Zone::Graveyard {
                return Err(LoweringError::native(format!(
                    "permanent.enter.self `from` zone `{zone_name}` is not supported in Batch 2C"
                )));
            }
            ensure_exact_atom_keys(map, &["field", "op", "value"], "from")?;
            EnterSelfQualifierSpec::EnteredFromZone { zone }
        }
        Some("tribute_unpaid") => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "tribute_unpaid")?;
            if map.get("op").and_then(Value::as_str) != Some("contains_any") {
                return Err(LoweringError::native(
                    "tribute_unpaid qualifier requires op == `contains_any`",
                ));
            }
            let items = exact_str_list(
                map.get("value").ok_or_else(|| {
                    LoweringError::native("tribute_unpaid qualifier missing value")
                })?,
                "tribute_unpaid.value",
            )?;
            if items != ["tribute"] {
                return Err(LoweringError::native(
                    "tribute_unpaid qualifier requires exact value `[\"tribute\"]`",
                ));
            }
            EnterSelfQualifierSpec::TributeUnpaid
        }
        Some("ravenous_entry_x_at_least") => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "ravenous_entry_x_at_least")?;
            if map.get("op").and_then(Value::as_str) != Some("eq") {
                return Err(LoweringError::native(
                    "ravenous_entry_x_at_least qualifier requires op == `eq`",
                ));
            }
            let value = exact_bool(
                map.get("value").ok_or_else(|| {
                    LoweringError::native("ravenous_entry_x_at_least qualifier missing value")
                })?,
                "ravenous_entry_x_at_least.value",
            )?;
            if !value {
                return Err(LoweringError::native(
                    "ravenous_entry_x_at_least qualifier requires boolean `true`",
                ));
            }
            EnterSelfQualifierSpec::RavenousXAtLeastThreshold {
                minimum_x: RAVENOUS_THRESHOLD_X,
            }
        }
        Some("declared_cast_cost_instances") => {
            ensure_exact_atom_keys(
                map,
                &["field", "op", "value"],
                "declared_cast_cost_instances",
            )?;
            if map.get("op").and_then(Value::as_str) != Some("contains_any") {
                return Err(LoweringError::native(
                    "declared_cast_cost_instances qualifier requires op == `contains_any`",
                ));
            }
            let raw_items = exact_str_list(
                map.get("value").ok_or_else(|| {
                    LoweringError::native("declared_cast_cost_instances qualifier missing value")
                })?,
                "declared_cast_cost_instances.value",
            )?;
            if raw_items.is_empty() {
                return Err(LoweringError::native(
                    "declared_cast_cost_instances qualifier must be non-empty",
                ));
            }
            let mut instances = Vec::with_capacity(raw_items.len());
            for item in raw_items {
                if !is_valid_bargain_cost_instance(item) {
                    return Err(LoweringError::native(format!(
                        "unsupported declared_cast_cost_instances entry `{item}`"
                    )));
                }
                if !instances.iter().any(|existing: &String| existing == item) {
                    instances.push(item.to_string());
                }
            }
            EnterSelfQualifierSpec::DeclaredCastCostPaid { instances }
        }
        Some("gift_cost_paid") => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "gift_cost_paid")?;
            if map.get("op").and_then(Value::as_str) != Some("truthy") {
                return Err(LoweringError::native(
                    "gift_cost_paid qualifier requires op == `truthy`",
                ));
            }
            let value = exact_bool(
                map.get("value").ok_or_else(|| {
                    LoweringError::native("gift_cost_paid qualifier missing value")
                })?,
                "gift_cost_paid.value",
            )?;
            if !value {
                return Err(LoweringError::native(
                    "gift_cost_paid qualifier requires boolean `true`",
                ));
            }
            EnterSelfQualifierSpec::GiftCostPaid
        }
        Some("variable_kicker_paid_entry") => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "variable_kicker_paid_entry")?;
            if map.get("op").and_then(Value::as_str) != Some("eq") {
                return Err(LoweringError::native(
                    "variable_kicker_paid_entry qualifier requires op == `eq`",
                ));
            }
            let value = exact_bool(
                map.get("value").ok_or_else(|| {
                    LoweringError::native("variable_kicker_paid_entry qualifier missing value")
                })?,
                "variable_kicker_paid_entry.value",
            )?;
            if !value {
                return Err(LoweringError::native(
                    "variable_kicker_paid_entry qualifier requires boolean `true`",
                ));
            }
            EnterSelfQualifierSpec::VariableKickerPaid
        }
        Some("fixed_public_state_condition") => {
            ensure_exact_atom_keys(
                map,
                &["field", "op", "value", "condition"],
                "fixed_public_state_condition",
            )?;
            if map.get("op").and_then(Value::as_str) != Some("truthy") {
                return Err(LoweringError::native(
                    "fixed_public_state_condition requires op == `truthy`",
                ));
            }
            if exact_bool(&map["value"], "fixed_public_state_condition.value")? != true {
                return Err(LoweringError::native(
                    "fixed_public_state_condition requires boolean `true`",
                ));
            }
            let inner = &map["condition"];
            let Some(parsed) = parse_enter_self_public_state(schema_version, inner)? else {
                return Ok(None);
            };
            parsed
        }
        _ => return Ok(None),
    };

    Ok(Some(EnterSelfTriggerSpec {
        qualifier,
        intervening,
        has_targets,
    }))
}

/// Lower a schema-v6 `spell.cast` trigger carrying one or more Batch 2C qualifiers.
///
/// Returns `Ok(None)` when the ability uses only baseline `spell.cast` predicates
/// (leaving it to existing `TriggerEvent::SpellCast` / `lower_spell_cast_subscription` /
/// `lower_spell_cast_observed` paths), or when an unrelated clause is present outside
/// Batch 2C's closed vocabulary. Fails closed with `Err` on malformed/contradictory
/// Batch 2C atoms.
pub fn lower_spell_cast_qualifier(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<SpellCastTriggerSpec>> {
    if schema_version < 6
        || ability.event != "spell.cast"
        || ability.active_zone != "battlefield"
        || ability.has_coverage(COVERAGE_BATCH)
        || non_null_opt(&ability.trigger_limit).is_some()
    {
        return Ok(None);
    }
    let Some(condition) = non_null_opt(&ability.event_condition) else {
        return Ok(None);
    };

    let mut clauses = Vec::new();
    if !flatten_all_conjuncts(condition, 0, &mut clauses) || clauses.is_empty() {
        return Ok(None);
    }

    // Check if at least one clause is a Batch 2C spell.cast qualifier before
    // failing closed on malformed Batch 2C shapes.
    let mut touches_2c = false;
    for clause in &clauses {
        if is_batch_2c_spell_cast_clause(clause) {
            touches_2c = true;
            break;
        }
    }
    if !touches_2c {
        return Ok(None);
    }

    let mut spec = SpellCastTriggerSpec {
        has_targets: non_null_opt(&ability.target_schema).is_some(),
        ..SpellCastTriggerSpec::default()
    };
    let mut saw_from_truthy = false;

    for clause in clauses {
        if !apply_spell_cast_clause(schema_version, clause, &mut spec, &mut saw_from_truthy)? {
            return Err(LoweringError::native(
                "unsupported clause combined with Batch 2C spell.cast qualifier",
            ));
        }
    }

    if saw_from_truthy && spec.origin.is_none() {
        return Err(LoweringError::native(
            "standalone `from` truthy clause requires an accompanying origin comparison",
        ));
    }
    if !spec.has_batch_2c_qualifier() {
        return Ok(None);
    }
    validate_spell_cast_spec(&spec)?;
    Ok(Some(spec))
}

// ---------------------------------------------------------------------------
// permanent.enter.self helpers
// ---------------------------------------------------------------------------

fn is_valid_bargain_cost_instance(raw: &str) -> bool {
    let mut parts = raw.split(':');
    let (Some(face), Some(kind), Some(index_raw), None) =
        (parts.next(), parts.next(), parts.next(), parts.next())
    else {
        return false;
    };
    if kind != "bargain" {
        return false;
    }
    if face.is_empty()
        || !face
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
    {
        return false;
    }
    matches!(index_raw.parse::<u32>(), Ok(n) if n >= 1)
}

fn parse_enter_self_public_state(
    schema_version: u16,
    inner: &Value,
) -> LoweringResult<Option<EnterSelfQualifierSpec>> {
    let Some(map) = inner.as_object() else {
        return Err(LoweringError::native(
            "fixed_public_state_condition.condition must be an object",
        ));
    };
    let kind = map
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("fixed_public_state_condition missing `kind`"))?;

    match kind {
        "public_fact_at_least" => {
            let exact = has_exact_keys(inner, PUBLIC_FACT_KEYS, "public_fact_at_least")?;
            let cond_ver = exact_u32(&exact["schema_version"], "public_fact_at_least.schema_version")?;
            if cond_ver != 4 {
                return Err(LoweringError::native(format!(
                    "public_fact_at_least requires schema_version 4, got {cond_ver}"
                )));
            }
            if !exact["counter_name"].is_null()
                || !exact["predicate"].is_null()
                || !exact["quantity"].is_null()
            {
                return Err(LoweringError::native(
                    "public_fact_at_least requires null counter_name, predicate, and quantity",
                ));
            }
            let amount = exact_u32(&exact["amount"], "public_fact_at_least.amount")?;
            if amount < 1 {
                return Err(LoweringError::native(
                    "public_fact_at_least.amount must be at least 1",
                ));
            }
            let fact_name = exact_nonempty_str(&exact["fact"], "public_fact_at_least.fact")?;
            let param = match &exact["fact_parameter"] {
                Value::Null => None,
                other => Some(exact_nonempty_str(
                    other,
                    "public_fact_at_least.fact_parameter",
                )?),
            };
            let fact = parse_enter_self_public_fact(fact_name, param, amount)?;
            Ok(Some(EnterSelfQualifierSpec::PublicFactAtLeast {
                fact,
                amount,
            }))
        }
        "query_count_at_least" => {
            let Some(clause) = parse_zone_count_clause(schema_version, inner)? else {
                return Ok(None);
            };
            if !matches!(clause.quantity.domain, QueryDomain::Graveyard { .. }) {
                return Ok(None);
            }
            Ok(Some(EnterSelfQualifierSpec::GraveyardCountAtLeast {
                quantity: clause.quantity,
                minimum: clause.minimum,
            }))
        }
        "any" => {
            let exact = has_exact_keys(inner, ANY_CONDITION_KEYS, "any_zone_count")?;
            let cond_ver = exact_u32(&exact["schema_version"], "any_zone_count.schema_version")?;
            if cond_ver != 6 {
                return Err(LoweringError::native(format!(
                    "any zone-count condition requires schema_version 6, got {cond_ver}"
                )));
            }
            if !exact["amount"].is_null() || !exact["counter_name"].is_null() {
                return Err(LoweringError::native(
                    "any zone-count condition requires null amount and counter_name",
                ));
            }
            let raw_terms = exact["terms"].as_array().ok_or_else(|| {
                LoweringError::native("any zone-count condition `terms` must be an array")
            })?;
            if raw_terms.is_empty() || raw_terms.len() > 8 {
                return Err(LoweringError::native(
                    "any zone-count condition `terms` length must be in 1..=8",
                ));
            }
            let mut terms = Vec::with_capacity(raw_terms.len());
            let mut has_graveyard = false;
            for raw_term in raw_terms {
                let Some(clause) = parse_zone_count_clause(schema_version, raw_term)? else {
                    return Ok(None);
                };
                if matches!(clause.quantity.domain, QueryDomain::Graveyard { .. }) {
                    has_graveyard = true;
                }
                terms.push(clause);
            }
            if !has_graveyard {
                return Ok(None);
            }
            Ok(Some(EnterSelfQualifierSpec::AnyZoneCountAtLeast { terms }))
        }
        _ => Ok(None),
    }
}

fn parse_enter_self_public_fact(
    fact_name: &str,
    param: Option<&str>,
    amount: u32,
) -> LoweringResult<EnterSelfPublicFact> {
    match (fact_name, param) {
        ("controller_attacked_this_turn", None) if amount == 1 => {
            Ok(EnterSelfPublicFact::ControllerAttackedThisTurn)
        }
        ("controller_permanent_left_this_turn", None) if amount == 1 => {
            Ok(EnterSelfPublicFact::ControllerPermanentLeftThisTurn)
        }
        ("any_creature_died_this_turn", None) if amount == 1 => {
            Ok(EnterSelfPublicFact::AnyCreatureDiedThisTurn)
        }
        ("opponent_lost_life_this_turn", None) if amount == 1 => {
            Ok(EnterSelfPublicFact::OpponentLostLifeThisTurn)
        }
        ("opponent_has_greater_metric", Some("land_count")) if amount == 1 => {
            Ok(EnterSelfPublicFact::OpponentHasGreaterMetric {
                metric: GreaterMetricKind::LandCount,
            })
        }
        ("opponent_has_greater_metric", Some("life")) if amount == 1 => {
            Ok(EnterSelfPublicFact::OpponentHasGreaterMetric {
                metric: GreaterMetricKind::Life,
            })
        }
        ("opponent_has_greater_metric", Some("creature_count")) if amount == 1 => {
            Ok(EnterSelfPublicFact::OpponentHasGreaterMetric {
                metric: GreaterMetricKind::CreatureCount,
            })
        }
        ("controller_below_starting_life", None) if amount == 1 => {
            Ok(EnterSelfPublicFact::ControllerBelowStartingLife)
        }
        ("controller_life_gained_this_turn", None) if amount == 1 => {
            Ok(EnterSelfPublicFact::ControllerLifeGainedThisTurn)
        }
        ("controller_graveyard_distinct_card_types", None) if amount >= 1 => {
            Ok(EnterSelfPublicFact::ControllerGraveyardDistinctCardTypes)
        }
        ("controller_largest_creature_type_group", None) if amount >= 1 => {
            Ok(EnterSelfPublicFact::ControllerLargestCreatureTypeGroup)
        }
        ("controller_has_not_completed_named_dungeon", Some("tomb")) if amount == 1 => {
            Ok(EnterSelfPublicFact::ControllerHasNotCompletedNamedDungeon {
                dungeon: NamedDungeon::Tomb,
            })
        }
        _ => Err(LoweringError::native(format!(
            "unsupported permanent.enter.self public_fact `{fact_name}` (param={param:?}, amount={amount})"
        ))),
    }
}

fn parse_zone_count_clause(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<Option<ZoneCountClause>> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("zone-count clause must be an object"))?;
    if map.get("kind").and_then(Value::as_str) != Some("query_count_at_least") {
        return Ok(None);
    }
    let exact = has_exact_keys(raw, QUERY_CONDITION_KEYS, "query_count_at_least")?;
    let cond_ver = exact_u32(&exact["schema_version"], "query_count_at_least.schema_version")?;
    if cond_ver != 2 {
        return Err(LoweringError::native(format!(
            "query_count_at_least requires schema_version 2, got {cond_ver}"
        )));
    }
    if !exact["counter_name"].is_null() || !exact["predicate"].is_null() {
        return Err(LoweringError::native(
            "query_count_at_least requires null counter_name and predicate",
        ));
    }
    let minimum = exact_i32(&exact["amount"], "query_count_at_least.amount")?;
    if minimum < 1 {
        return Err(LoweringError::native(
            "query_count_at_least.amount must be at least 1",
        ));
    }
    let quantity = lower_public_query(&exact["quantity"], schema_version)?;
    if !matches!(
        quantity.domain,
        QueryDomain::Battlefield | QueryDomain::Graveyard { .. }
    ) {
        return Ok(None);
    }
    Ok(Some(ZoneCountClause { quantity, minimum }))
}

// ---------------------------------------------------------------------------
// spell.cast helpers
// ---------------------------------------------------------------------------

fn is_batch_2c_spell_cast_clause(node: &Value) -> bool {
    let Some(map) = node.as_object() else {
        return false;
    };
    if let Some(inner) = map.get("not") {
        return is_batch_2c_spell_cast_clause(inner);
    }
    if let Some(items) = map.get("any").and_then(Value::as_array) {
        return items.iter().any(is_batch_2c_spell_cast_clause);
    }
    match map.get("field").and_then(Value::as_str) {
        Some(
            "from"
            | "creature_target_controllers"
            | "qualified_spell_cast_number"
            | "source_annotation.chosen_color"
            | "source_annotation.chosen_creature_type"
            | "kicked"
            | "has_x_cost"
            | "caster_x_cost_spell_number",
        ) => true,
        Some("controller") => {
            map.get("value").and_then(Value::as_str) == Some("$active_player")
        }
        Some("active_player") => true,
        _ => false,
    }
}

fn apply_spell_cast_clause(
    schema_version: u16,
    clause: &Value,
    spec: &mut SpellCastTriggerSpec,
    saw_from_truthy: &mut bool,
) -> LoweringResult<bool> {
    let Some(map) = clause.as_object() else {
        return Ok(false);
    };

    // Negation forms: excluded spell types or negated qualified_spell_cast_number.
    if map.len() == 1 && map.contains_key("not") {
        let inner = &map["not"];
        let Some(inner_map) = inner.as_object() else {
            return Err(LoweringError::native("`not` clause must wrap an object"));
        };
        if inner_map.get("field").and_then(Value::as_str) == Some("types") {
            let types = parse_types_contains_any(inner_map, "not.types")?;
            for ty in types {
                push_unique(&mut spec.excluded_types, ty);
            }
            return Ok(true);
        }
        if inner_map.get("field").and_then(Value::as_str) == Some("qualified_spell_cast_number") {
            if spec.qualified_spell_cast_number.is_some() {
                return Err(LoweringError::native(
                    "duplicate qualified_spell_cast_number clause",
                ));
            }
            let mut qspec = parse_qualified_spell_cast_number(schema_version, inner)?;
            qspec.negated = true;
            spec.qualified_spell_cast_number = Some(qspec);
            return Ok(true);
        }
        return Ok(false);
    }

    // Disjunction form: *The Lost and the Damned* (`from != hand` OR `owner != controller`).
    if map.len() == 1 && map.contains_key("any") {
        if is_lost_and_damned_origin_any(&map["any"]) {
            set_once(&mut spec.origin, SpellOriginFilter::NotFromHandOrNotOwnedByController, "origin")?;
            return Ok(true);
        }
        return Ok(false);
    }

    let Some(field) = map.get("field").and_then(Value::as_str) else {
        return Ok(false);
    };

    match field {
        "controller" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "controller")?;
            let op = exact_str(&map["op"], "controller.op")?;
            let val = exact_str(&map["value"], "controller.value")?;
            match (op, val) {
                ("eq", "$source.controller") => {
                    if spec.caster != SpellCasterRelation::Any {
                        return Err(LoweringError::native("duplicate/conflicting controller clause"));
                    }
                    spec.caster = SpellCasterRelation::Controller;
                }
                ("eq", "$source.owner") => {
                    if spec.caster != SpellCasterRelation::Any {
                        return Err(LoweringError::native("duplicate/conflicting controller clause"));
                    }
                    spec.caster = SpellCasterRelation::SourceOwner;
                }
                ("ne", "$source.controller") => {
                    set_once(
                        &mut spec.caster_excluded_controller,
                        PlayerRelation::Controller,
                        "controller != $source.controller",
                    )?;
                    if spec.caster == SpellCasterRelation::Any {
                        spec.caster = SpellCasterRelation::Opponent;
                    }
                }
                ("eq", "$active_player") => {
                    set_once(
                        &mut spec.active_player_relation,
                        ActivePlayerRelation::IsActivePlayer,
                        "active_player_relation",
                    )?;
                }
                ("ne", "$active_player") => {
                    set_once(
                        &mut spec.active_player_relation,
                        ActivePlayerRelation::NotActivePlayer,
                        "active_player_relation",
                    )?;
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "unsupported spell.cast controller clause ({op}, {val})"
                    )));
                }
            }
            Ok(true)
        }
        "active_player" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "active_player")?;
            let op = exact_str(&map["op"], "active_player.op")?;
            let val = exact_str(&map["value"], "active_player.value")?;
            if val != "$source.controller" {
                return Err(LoweringError::native(format!(
                    "unsupported spell.cast active_player value `{val}`"
                )));
            }
            let rel = match op {
                "eq" => ActivePlayerRelation::IsActivePlayer,
                "ne" => ActivePlayerRelation::NotActivePlayer,
                _ => {
                    return Err(LoweringError::native(format!(
                        "unsupported spell.cast active_player op `{op}`"
                    )));
                }
            };
            set_once(&mut spec.active_player_relation, rel, "active_player_relation")?;
            Ok(true)
        }
        "card" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "card")?;
            if exact_str(&map["op"], "card.op")? != "eq"
                || exact_str(&map["value"], "card.value")? != "$source.ref"
            {
                return Err(LoweringError::native(
                    "unsupported spell.cast `card` clause (expected eq $source.ref)",
                ));
            }
            if spec.subject != SpellCastSubject::Any {
                return Err(LoweringError::native("duplicate spell.cast `card` clause"));
            }
            spec.subject = SpellCastSubject::Source;
            Ok(true)
        }
        "from" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "from")?;
            let op = exact_str(&map["op"], "from.op")?;
            match op {
                "truthy" => {
                    if !exact_bool(&map["value"], "from.value")? {
                        return Err(LoweringError::native("`from` truthy clause must be true"));
                    }
                    if *saw_from_truthy {
                        return Err(LoweringError::native(
                            "duplicate `from` truthy clause in spell.cast trigger",
                        ));
                    }
                    *saw_from_truthy = true;
                }
                "eq" => {
                    let zone_name = exact_nonempty_str(&map["value"], "from.value")?;
                    let zone = parse_zone(zone_name)?;
                    set_once(&mut spec.origin, SpellOriginFilter::Eq { zone }, "origin")?;
                }
                "ne" => {
                    let zone_name = exact_nonempty_str(&map["value"], "from.value")?;
                    let zone = parse_zone(zone_name)?;
                    set_once(&mut spec.origin, SpellOriginFilter::Ne { zone }, "origin")?;
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "unsupported spell.cast `from` op `{op}`"
                    )));
                }
            }
            Ok(true)
        }
        "physical_card" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "physical_card")?;
            if exact_str(&map["op"], "physical_card.op")? != "eq" {
                return Err(LoweringError::native(
                    "spell.cast `physical_card` requires op == `eq`",
                ));
            }
            let flag = exact_bool(&map["value"], "physical_card.value")?;
            set_once(&mut spec.physical_card, flag, "physical_card")?;
            Ok(true)
        }
        "owner" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "owner")?;
            let op = exact_str(&map["op"], "owner.op")?;
            let val = exact_str(&map["value"], "owner.value")?;
            let rel = match (op, val) {
                ("eq", "$source.controller") => SeatRelation::ContextController,
                ("ne", "$source.controller") => SeatRelation::Opponent,
                ("eq", "$source.owner") => SeatRelation::SourceOwner,
                _ => {
                    return Err(LoweringError::native(format!(
                        "unsupported spell.cast `owner` clause ({op}, {val})"
                    )));
                }
            };
            set_once(&mut spec.owner, rel, "owner")?;
            Ok(true)
        }
        "creature_target_controllers" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "creature_target_controllers")?;
            let op = exact_str(&map["op"], "creature_target_controllers.op")?;
            let filter = match op {
                "count_gte" => {
                    let minimum = exact_u32(&map["value"], "creature_target_controllers.value")?;
                    if minimum < 1 {
                        return Err(LoweringError::native(
                            "creature_target_controllers count_gte value must be >= 1",
                        ));
                    }
                    CreatureTargetControllerFilter::CountAtLeast { minimum }
                }
                "contains_any" => {
                    let raw_items =
                        exact_str_list(&map["value"], "creature_target_controllers.value")?;
                    if raw_items.is_empty() {
                        return Err(LoweringError::native(
                            "creature_target_controllers contains_any value must be non-empty",
                        ));
                    }
                    let mut controllers = Vec::with_capacity(raw_items.len());
                    for raw_rel in raw_items {
                        let rel = match raw_rel {
                            "$source.controller" => PlayerRelation::Controller,
                            _ => {
                                return Err(LoweringError::native(format!(
                                    "unsupported creature_target_controllers relation `{raw_rel}`"
                                )));
                            }
                        };
                        push_unique(&mut controllers, rel);
                    }
                    CreatureTargetControllerFilter::ContainsAny { controllers }
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "unsupported creature_target_controllers op `{op}`"
                    )));
                }
            };
            set_once(
                &mut spec.creature_target_controllers,
                filter,
                "creature_target_controllers",
            )?;
            Ok(true)
        }
        "qualified_spell_cast_number" => {
            let qspec = parse_qualified_spell_cast_number(schema_version, clause)?;
            set_once(
                &mut spec.qualified_spell_cast_number,
                qspec,
                "qualified_spell_cast_number",
            )?;
            Ok(true)
        }
        "caster_spell_number" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "caster_spell_number")?;
            if exact_str(&map["op"], "caster_spell_number.op")? != "eq" {
                return Err(LoweringError::native(
                    "caster_spell_number requires op == `eq`",
                ));
            }
            let n = exact_u32(&map["value"], "caster_spell_number.value")?;
            if n < 1 {
                return Err(LoweringError::native(
                    "caster_spell_number value must be >= 1",
                ));
            }
            set_once(&mut spec.caster_spell_number, n, "caster_spell_number")?;
            Ok(true)
        }
        "source_annotation.chosen_color" => {
            ensure_exact_atom_keys(
                map,
                &["field", "op", "value"],
                "source_annotation.chosen_color",
            )?;
            if exact_str(&map["op"], "chosen_color.op")? != "in"
                || exact_str(&map["value"], "chosen_color.value")? != "$context.colors"
            {
                return Err(LoweringError::native(
                    "source_annotation.chosen_color requires `in $context.colors`",
                ));
            }
            set_once(
                &mut spec.chosen_annotation,
                SourceChosenAnnotationFilter::ChosenColorInSpellColors,
                "chosen_annotation",
            )?;
            Ok(true)
        }
        "source_annotation.chosen_creature_type" => {
            ensure_exact_atom_keys(
                map,
                &["field", "op", "value"],
                "source_annotation.chosen_creature_type",
            )?;
            if exact_str(&map["op"], "chosen_creature_type.op")? != "in"
                || exact_str(&map["value"], "chosen_creature_type.value")? != "$context.subtypes"
            {
                return Err(LoweringError::native(
                    "source_annotation.chosen_creature_type requires `in $context.subtypes`",
                ));
            }
            set_once(
                &mut spec.chosen_annotation,
                SourceChosenAnnotationFilter::ChosenCreatureTypeInSpellSubtypes,
                "chosen_annotation",
            )?;
            Ok(true)
        }
        "kicked" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "kicked")?;
            if exact_str(&map["op"], "kicked.op")? != "truthy" {
                return Err(LoweringError::native("`kicked` requires op == `truthy`"));
            }
            let flag = exact_bool(&map["value"], "kicked.value")?;
            if !flag {
                return Err(LoweringError::native("`kicked` value must be boolean `true`"));
            }
            set_once(&mut spec.kicked, flag, "kicked")?;
            Ok(true)
        }
        "has_x_cost" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "has_x_cost")?;
            if exact_str(&map["op"], "has_x_cost.op")? != "truthy" {
                return Err(LoweringError::native("`has_x_cost` requires op == `truthy`"));
            }
            let flag = exact_bool(&map["value"], "has_x_cost.value")?;
            if !flag {
                return Err(LoweringError::native(
                    "`has_x_cost` value must be boolean `true`",
                ));
            }
            set_once(&mut spec.has_x_cost, flag, "has_x_cost")?;
            Ok(true)
        }
        "caster_x_cost_spell_number" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "caster_x_cost_spell_number")?;
            if exact_str(&map["op"], "caster_x_cost_spell_number.op")? != "eq" {
                return Err(LoweringError::native(
                    "caster_x_cost_spell_number requires op == `eq`",
                ));
            }
            let n = exact_u32(&map["value"], "caster_x_cost_spell_number.value")?;
            if n < 1 {
                return Err(LoweringError::native(
                    "caster_x_cost_spell_number value must be >= 1",
                ));
            }
            set_once(&mut spec.x_cost_spell_number, n, "x_cost_spell_number")?;
            Ok(true)
        }
        "types" => {
            let types = parse_types_contains_any(map, "types")?;
            for ty in types {
                push_unique(&mut spec.types_any, ty);
            }
            Ok(true)
        }
        "supertypes" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "supertypes")?;
            if exact_str(&map["op"], "supertypes.op")? != "contains_any" {
                return Err(LoweringError::native(
                    "spell.cast `supertypes` requires op == `contains_any`",
                ));
            }
            let raw = exact_str_list(&map["value"], "supertypes.value")?;
            if raw.is_empty() {
                return Err(LoweringError::native("supertypes list must be non-empty"));
            }
            for item in raw {
                let st = parse_supertype(item)?;
                push_unique(&mut spec.supertypes_any, st);
            }
            Ok(true)
        }
        "subtypes" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "subtypes")?;
            if exact_str(&map["op"], "subtypes.op")? != "contains_any" {
                return Err(LoweringError::native(
                    "spell.cast `subtypes` requires op == `contains_any`",
                ));
            }
            let raw = exact_str_list(&map["value"], "subtypes.value")?;
            if raw.is_empty() {
                return Err(LoweringError::native("subtypes list must be non-empty"));
            }
            for item in raw {
                let normalized = item.trim().to_ascii_lowercase();
                if normalized.is_empty()
                    || !normalized
                        .bytes()
                        .all(|b| b.is_ascii_lowercase() || b == b'-')
                {
                    return Err(LoweringError::native(format!(
                        "invalid spell.cast subtype `{item}`"
                    )));
                }
                push_unique(&mut spec.subtypes_any, normalized);
            }
            Ok(true)
        }
        "colors" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "colors")?;
            if exact_str(&map["op"], "colors.op")? != "contains_any" {
                return Err(LoweringError::native(
                    "spell.cast `colors` requires op == `contains_any`",
                ));
            }
            let raw = exact_str_list(&map["value"], "colors.value")?;
            if raw.is_empty() {
                return Err(LoweringError::native("colors list must be non-empty"));
            }
            for item in raw {
                let color = parse_color(item)?;
                push_unique(&mut spec.colors_any, color);
            }
            Ok(true)
        }
        "keywords" => {
            ensure_exact_atom_keys(map, &["field", "op", "value"], "keywords")?;
            if exact_str(&map["op"], "keywords.op")? != "contains_any" {
                return Err(LoweringError::native(
                    "spell.cast `keywords` requires op == `contains_any`",
                ));
            }
            let raw = exact_str_list(&map["value"], "keywords.value")?;
            if raw.is_empty() {
                return Err(LoweringError::native("keywords list must be non-empty"));
            }
            for item in raw {
                let kw = parse_keyword(item)?;
                push_unique(&mut spec.keywords_any, kw);
            }
            Ok(true)
        }
        "fixed_public_state_condition" => {
            // *Kalamax, the Stormsire*: source must be tapped on the battlefield.
            let tapped = parse_source_tapped_condition(clause)?;
            set_once(&mut spec.source_tapped_required, tapped, "source_tapped_required")?;
            Ok(true)
        }
        _ => Ok(false),
    }
}

fn parse_qualified_spell_cast_number(
    schema_version: u16,
    clause: &Value,
) -> LoweringResult<QualifiedSpellCastNumberSpec> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "qualified_spell_cast_number requires schema_version 6+",
        ));
    }
    let map = clause
        .as_object()
        .ok_or_else(|| LoweringError::native("qualified_spell_cast_number must be an object"))?;
    let atom_ver = map
        .get("schema_version")
        .ok_or_else(|| LoweringError::native("qualified_spell_cast_number missing schema_version"))?;
    let ver = exact_u32(atom_ver, "qualified_spell_cast_number.schema_version")?;
    let (exact, minimum_colors) = match ver {
        1 => (
            has_exact_keys(clause, QUALIFIED_CAST_V1_KEYS, "qualified_spell_cast_number")?,
            None,
        ),
        2 => {
            let exact =
                has_exact_keys(clause, QUALIFIED_CAST_V2_KEYS, "qualified_spell_cast_number")?;
            let min_c = exact_u32(
                &exact["minimum_colors"],
                "qualified_spell_cast_number.minimum_colors",
            )?;
            if min_c == 0 || min_c > 5 {
                return Err(LoweringError::native(
                    "qualified_spell_cast_number.minimum_colors must be in 1..=5",
                ));
            }
            (exact, Some(min_c as u8))
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported qualified_spell_cast_number schema_version {ver}"
            )));
        }
    };
    if exact_str(&exact["field"], "qualified_spell_cast_number.field")?
        != "qualified_spell_cast_number"
        || exact_str(&exact["op"], "qualified_spell_cast_number.op")? != "eq"
    {
        return Err(LoweringError::native(
            "qualified_spell_cast_number requires op == `eq`",
        ));
    }
    let ordinal = exact_u32(&exact["value"], "qualified_spell_cast_number.value")?;
    if ordinal < 1 {
        return Err(LoweringError::native(
            "qualified_spell_cast_number.value must be >= 1",
        ));
    }

    let query_val = &exact["query"];
    let query_map = query_val
        .as_object()
        .ok_or_else(|| LoweringError::native("qualified_spell_cast_number.query must be an object"))?;
    let qver = exact_u32(
        query_map.get("schema_version").ok_or_else(|| {
            LoweringError::native("qualified_spell_cast_number.query missing schema_version")
        })?,
        "qualified_spell_cast_number.query.schema_version",
    )?;
    let (q_exact, origin) = match qver {
        1 => (
            has_exact_keys(query_val, QUALIFIED_QUERY_V1_KEYS, "qualified_spell_query")?,
            None,
        ),
        2 => {
            let q_exact =
                has_exact_keys(query_val, QUALIFIED_QUERY_V2_KEYS, "qualified_spell_query")?;
            let origin_name = exact_nonempty_str(&q_exact["origin"], "qualified_spell_query.origin")?;
            let zone = parse_zone(origin_name)?;
            (q_exact, Some(zone))
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported qualified_spell_cast_number.query schema_version {qver}"
            )));
        }
    };
    if exact_str(&q_exact["event"], "qualified_spell_query.event")? != "spell_cast" {
        return Err(LoweringError::native(
            "qualified_spell_cast_number.query.event must be `spell_cast`",
        ));
    }
    if exact_str(&q_exact["reduction"], "qualified_spell_query.reduction")? != "count" {
        return Err(LoweringError::native(
            "qualified_spell_cast_number.query.reduction must be `count`",
        ));
    }
    let relation = match exact_str(&q_exact["relation"], "qualified_spell_query.relation")? {
        "controller" => PlayerRelation::Controller,
        "opponent" => PlayerRelation::Opponent,
        "any" => PlayerRelation::Any,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported qualified_spell_query.relation `{other}`"
            )));
        }
    };
    let types_all = parse_card_type_vec(&q_exact["types_all"], "qualified_spell_query.types_all")?;
    let types_any = parse_card_type_vec(&q_exact["types_any"], "qualified_spell_query.types_any")?;
    let excluded_types = parse_card_type_vec(
        &q_exact["excluded_types"],
        "qualified_spell_query.excluded_types",
    )?;

    Ok(QualifiedSpellCastNumberSpec {
        ordinal,
        negated: false,
        minimum_colors,
        query: QualifiedSpellHistoryQuery {
            relation,
            types_all,
            types_any,
            excluded_types,
            origin,
        },
    })
}

fn parse_source_tapped_condition(clause: &Value) -> LoweringResult<bool> {
    let outer = has_exact_keys(
        clause,
        &["field", "op", "value", "condition"],
        "fixed_public_state_condition",
    )?;
    if exact_str(&outer["op"], "fixed_public_state_condition.op")? != "truthy"
        || !exact_bool(&outer["value"], "fixed_public_state_condition.value")?
    {
        return Err(LoweringError::native(
            "fixed_public_state_condition requires op == `truthy` and value == true",
        ));
    }
    let cond = has_exact_keys(
        &outer["condition"],
        QUERY_CONDITION_KEYS,
        "source_matches_query",
    )?;
    if exact_str(&cond["kind"], "source_matches_query.kind")? != "source_matches_query"
        || exact_u32(&cond["schema_version"], "source_matches_query.schema_version")? != 2
        || !cond["amount"].is_null()
        || !cond["counter_name"].is_null()
        || !cond["quantity"].is_null()
    {
        return Err(LoweringError::native(
            "unsupported source_matches_query envelope on spell.cast",
        ));
    }
    let pred = has_exact_keys(
        &cond["predicate"],
        SOURCE_MATCHES_QUERY_PREDICATE_KEYS,
        "source_matches_query.predicate",
    )?;
    if exact_str_list(&pred["zones"], "predicate.zones")? != ["battlefield"]
        || !pred["colorless"].is_null()
        || !pred["controller"].is_null()
        || !pred["exclude_ref"].is_null()
        || !pred["known_to_actor"].is_null()
        || !pred["owner"].is_null()
        || !pred["tapped"].is_null()
        || !pred["token"].is_null()
        || exact_bool(&pred["include_phased_out"], "predicate.include_phased_out")?
        || !exact_str_list(&pred["colors_all"], "predicate.colors_all")?.is_empty()
        || !exact_str_list(&pred["colors_any"], "predicate.colors_any")?.is_empty()
        || !exact_str_list(&pred["excluded_subtypes"], "predicate.excluded_subtypes")?.is_empty()
        || !exact_str_list(&pred["excluded_types"], "predicate.excluded_types")?.is_empty()
        || !exact_str_list(&pred["keywords_all"], "predicate.keywords_all")?.is_empty()
        || !exact_str_list(&pred["subtypes_all"], "predicate.subtypes_all")?.is_empty()
        || !exact_str_list(&pred["subtypes_any"], "predicate.subtypes_any")?.is_empty()
        || !exact_str_list(&pred["supertypes_all"], "predicate.supertypes_all")?.is_empty()
        || !exact_str_list(&pred["types_all"], "predicate.types_all")?.is_empty()
        || !exact_str_list(&pred["types_any"], "predicate.types_any")?.is_empty()
    {
        return Err(LoweringError::native(
            "source_matches_query predicate on spell.cast must restrict only tapped state",
        ));
    }
    let sp = has_exact_keys(
        &pred["state_predicate"],
        STATE_PREDICATE_KEYS,
        "state_predicate",
    )?;
    if !sp["counter_name"].is_null()
        || !sp["minimum_counter_count"].is_null()
        || exact_bool(&sp["entered_this_turn"], "state_predicate.entered_this_turn")?
    {
        return Err(LoweringError::native(
            "state_predicate on spell.cast must restrict only tapped state",
        ));
    }
    exact_bool(&sp["tapped"], "state_predicate.tapped")
}

fn is_lost_and_damned_origin_any(any_val: &Value) -> bool {
    let Some(items) = any_val.as_array() else {
        return false;
    };
    if items.len() != 2 {
        return false;
    }
    let from_ne_hand = serde_json::json!({"field": "from", "op": "ne", "value": "hand"});
    let owner_not_ctrl = serde_json::json!({
        "all": [
            {"field": "owner", "op": "truthy", "value": true},
            {"field": "owner", "op": "ne", "value": "$source.controller"}
        ]
    });
    (exact_json_eq(&items[0], &from_ne_hand) && exact_json_eq(&items[1], &owner_not_ctrl))
        || (exact_json_eq(&items[1], &from_ne_hand) && exact_json_eq(&items[0], &owner_not_ctrl))
}

fn validate_spell_cast_spec(spec: &SpellCastTriggerSpec) -> LoweringResult<()> {
    if spec.caster == SpellCasterRelation::Controller
        && spec.caster_excluded_controller == Some(PlayerRelation::Controller)
    {
        return Err(LoweringError::native(
            "contradictory spell.cast controller == and != $source.controller",
        ));
    }
    if spec.x_cost_spell_number.is_some() && spec.has_x_cost != Some(true) {
        return Err(LoweringError::native(
            "caster_x_cost_spell_number requires has_x_cost == true",
        ));
    }
    if let Some(qspec) = &spec.qualified_spell_cast_number {
        if let Some(origin_zone) = qspec.query.origin {
            if let Some(SpellOriginFilter::Eq { zone }) = spec.origin {
                if zone != origin_zone {
                    return Err(LoweringError::native(
                        "qualified_spell_cast_number.query.origin conflicts with spell `from` filter",
                    ));
                }
            }
        }
    }
    for ty in &spec.types_any {
        if spec.excluded_types.contains(ty) {
            return Err(LoweringError::native(
                "contradictory spell.cast type in both types_any and excluded_types",
            ));
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Generic strict JSON helpers
// ---------------------------------------------------------------------------

fn non_null_opt(value: &Option<Value>) -> Option<&Value> {
    value.as_ref().filter(|v| !v.is_null())
}

fn ensure_exact_atom_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(LoweringError::native(format!(
            "{label} clause must contain exact keys {expected:?}"
        )));
    }
    Ok(())
}

fn set_once<T>(slot: &mut Option<T>, value: T, label: &str) -> LoweringResult<()> {
    if slot.is_some() {
        return Err(LoweringError::native(format!(
            "duplicate `{label}` clause in spell.cast trigger"
        )));
    }
    *slot = Some(value);
    Ok(())
}

fn push_unique<T: PartialEq>(items: &mut Vec<T>, item: T) {
    if !items.contains(&item) {
        items.push(item);
    }
}

fn flatten_all_conjuncts<'a>(node: &'a Value, depth: u8, out: &mut Vec<&'a Value>) -> bool {
    if depth > MAX_AST_DEPTH {
        return false;
    }
    if let Some(map) = node.as_object() {
        if map.len() == 1 {
            if let Some(items) = map.get("all").and_then(Value::as_array) {
                if items.is_empty() {
                    return false;
                }
                for item in items {
                    if !flatten_all_conjuncts(item, depth + 1, out) {
                        return false;
                    }
                }
                return true;
            }
        }
    }
    out.push(node);
    true
}

fn parse_types_contains_any(map: &Map<String, Value>, label: &str) -> LoweringResult<Vec<CardType>> {
    ensure_exact_atom_keys(map, &["field", "op", "value"], label)?;
    if exact_str(&map["op"], &format!("{label}.op"))? != "contains_any" {
        return Err(LoweringError::native(format!(
            "{label} requires op == `contains_any`"
        )));
    }
    parse_card_type_vec(&map["value"], &format!("{label}.value")).and_then(|types| {
        if types.is_empty() {
            Err(LoweringError::native(format!(
                "{label} types list must be non-empty"
            )))
        } else {
            Ok(types)
        }
    })
}

fn parse_card_type_vec(value: &Value, label: &str) -> LoweringResult<Vec<CardType>> {
    let raw = exact_str_list(value, label)?;
    let mut out = Vec::with_capacity(raw.len());
    for item in raw {
        let ty = parse_card_type(item)?;
        push_unique(&mut out, ty);
    }
    Ok(out)
}

fn parse_supertype(raw: &str) -> LoweringResult<SpellSupertype> {
    match raw {
        "basic" => Ok(SpellSupertype::Basic),
        "legendary" => Ok(SpellSupertype::Legendary),
        "snow" => Ok(SpellSupertype::Snow),
        "world" => Ok(SpellSupertype::World),
        "ongoing" => Ok(SpellSupertype::Ongoing),
        _ => Err(LoweringError::native(format!(
            "unsupported spell.cast supertype `{raw}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn make_ability(event: &str, coverage: &[&str], condition: Value) -> AbilityIR {
        AbilityIR {
            event: event.to_string(),
            active_zone: "battlefield".to_string(),
            coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
            event_condition: Some(condition),
            ..AbilityIR::default()
        }
    }

    fn public_fact_cond(fact: &str, param: Value, amount: u32) -> Value {
        json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "amount": amount,
                "counter_name": null,
                "fact": fact,
                "fact_parameter": param,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            }
        })
    }

    #[test]
    fn rejects_pre_v6_schema_versions() {
        let ab = make_ability(
            "permanent.enter.self",
            &[COVERAGE_PUBLIC_STATE_INTERVENING],
            public_fact_cond("controller_attacked_this_turn", Value::Null, 1),
        );
        assert_eq!(lower_enter_or_cast_trigger(5, &ab).unwrap(), None);
        assert!(lower_enter_or_cast_trigger(6, &ab).unwrap().is_some());
    }

    #[test]
    fn lowers_raid_revolt_morbid_and_opponent_lost_life_enter_self() {
        let cases = [
            (
                "controller_attacked_this_turn",
                Value::Null,
                1,
                EnterSelfPublicFact::ControllerAttackedThisTurn,
            ),
            (
                "controller_permanent_left_this_turn",
                Value::Null,
                1,
                EnterSelfPublicFact::ControllerPermanentLeftThisTurn,
            ),
            (
                "any_creature_died_this_turn",
                Value::Null,
                1,
                EnterSelfPublicFact::AnyCreatureDiedThisTurn,
            ),
            (
                "opponent_lost_life_this_turn",
                Value::Null,
                1,
                EnterSelfPublicFact::OpponentLostLifeThisTurn,
            ),
            (
                "opponent_has_greater_metric",
                json!("land_count"),
                1,
                EnterSelfPublicFact::OpponentHasGreaterMetric {
                    metric: GreaterMetricKind::LandCount,
                },
            ),
            (
                "controller_graveyard_distinct_card_types",
                Value::Null,
                4,
                EnterSelfPublicFact::ControllerGraveyardDistinctCardTypes,
            ),
        ];
        for (fact, param, amount, expected) in cases {
            let ab = make_ability(
                "permanent.enter.self",
                &[COVERAGE_PUBLIC_STATE_INTERVENING],
                public_fact_cond(fact, param, amount),
            );
            let spec = lower_enter_self_qualifier(6, &ab).unwrap().unwrap();
            assert!(spec.intervening);
            assert_eq!(
                spec.qualifier,
                EnterSelfQualifierSpec::PublicFactAtLeast {
                    fact: expected,
                    amount,
                }
            );
        }
        // Fail closed on unknown fact and integer-as-bool value.
        let bad_fact = make_ability(
            "permanent.enter.self",
            &[COVERAGE_PUBLIC_STATE_INTERVENING],
            public_fact_cond("unknown_fact", Value::Null, 1),
        );
        assert!(lower_enter_self_qualifier(6, &bad_fact).is_err());

        let int_bool = make_ability(
            "permanent.enter.self",
            &[],
            json!({"field": "gift_cost_paid", "op": "truthy", "value": 1}),
        );
        assert!(lower_enter_self_qualifier(6, &int_bool).is_err());
    }

    #[test]
    fn lowers_enter_self_from_tribute_ravenous_bargain_gift_and_kicker() {
        let from_gy = make_ability(
            "permanent.enter.self",
            &[],
            json!({"field": "from", "op": "eq", "value": "graveyard"}),
        );
        assert_eq!(
            lower_enter_self_qualifier(6, &from_gy).unwrap().unwrap().qualifier,
            EnterSelfQualifierSpec::EnteredFromZone {
                zone: Zone::Graveyard
            }
        );

        let tribute = make_ability(
            "permanent.enter.self",
            &[],
            json!({"field": "tribute_unpaid", "op": "contains_any", "value": ["tribute"]}),
        );
        assert_eq!(
            lower_enter_self_qualifier(6, &tribute).unwrap().unwrap().qualifier,
            EnterSelfQualifierSpec::TributeUnpaid
        );

        let ravenous = make_ability(
            "permanent.enter.self",
            &[],
            json!({"field": "ravenous_entry_x_at_least", "op": "eq", "value": true}),
        );
        assert_eq!(
            lower_enter_self_qualifier(6, &ravenous).unwrap().unwrap().qualifier,
            EnterSelfQualifierSpec::RavenousXAtLeastThreshold { minimum_x: 5 }
        );

        let bargain = make_ability(
            "permanent.enter.self",
            &[],
            json!({
                "field": "declared_cast_cost_instances",
                "op": "contains_any",
                "value": ["front:bargain:1"]
            }),
        );
        assert_eq!(
            lower_enter_self_qualifier(6, &bargain).unwrap().unwrap().qualifier,
            EnterSelfQualifierSpec::DeclaredCastCostPaid {
                instances: vec!["front:bargain:1".to_string()],
            }
        );

        let gift = make_ability(
            "permanent.enter.self",
            &[],
            json!({"field": "gift_cost_paid", "op": "truthy", "value": true}),
        );
        assert_eq!(
            lower_enter_self_qualifier(6, &gift).unwrap().unwrap().qualifier,
            EnterSelfQualifierSpec::GiftCostPaid
        );

        let kicker = make_ability(
            "permanent.enter.self",
            &[],
            json!({"field": "variable_kicker_paid_entry", "op": "eq", "value": true}),
        );
        assert_eq!(
            lower_enter_self_qualifier(6, &kicker).unwrap().unwrap().qualifier,
            EnterSelfQualifierSpec::VariableKickerPaid
        );

        // Fail closed on unsupported declared cost kind and non-graveyard origin.
        let bad_bargain = make_ability(
            "permanent.enter.self",
            &[],
            json!({
                "field": "declared_cast_cost_instances",
                "op": "contains_any",
                "value": ["front:squad:1"]
            }),
        );
        assert!(lower_enter_self_qualifier(6, &bad_bargain).is_err());
        let bad_from = make_ability(
            "permanent.enter.self",
            &[],
            json!({"field": "from", "op": "eq", "value": "hand"}),
        );
        assert!(lower_enter_self_qualifier(6, &bad_from).is_err());
    }

    #[test]
    fn lowers_enter_self_graveyard_count_and_desert_any() {
        let locked = make_ability(
            "permanent.enter.self",
            &[COVERAGE_PUBLIC_STATE_INTERVENING],
            json!({
                "field": "fixed_public_state_condition",
                "op": "truthy",
                "value": true,
                "condition": {
                    "amount": 5,
                    "counter_name": null,
                    "kind": "query_count_at_least",
                    "predicate": null,
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "mana_colors": [],
                        "multiplier": 1,
                        "offset": 0,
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
                            "token": false,
                            "types_all": [],
                            "types_any": [],
                            "zones": ["graveyard"]
                        },
                        "reduction": "object_count",
                        "schema_version": 2,
                        "scope": "controller_zone"
                    },
                    "schema_version": 2
                }
            }),
        );
        match lower_enter_self_qualifier(6, &locked).unwrap().unwrap().qualifier {
            EnterSelfQualifierSpec::GraveyardCountAtLeast { quantity, minimum } => {
                assert_eq!(minimum, 5);
                assert!(matches!(quantity.domain, QueryDomain::Graveyard { .. }));
            }
            other => panic!("unexpected qualifier: {other:?}"),
        }

        let desert_any = make_ability(
            "permanent.enter.self",
            &[COVERAGE_PUBLIC_STATE_INTERVENING],
            json!({
                "field": "fixed_public_state_condition",
                "op": "truthy",
                "value": true,
                "condition": {
                    "amount": null,
                    "counter_name": null,
                    "kind": "any",
                    "schema_version": 6,
                    "terms": [
                        {
                            "amount": 1,
                            "counter_name": null,
                            "kind": "query_count_at_least",
                            "predicate": null,
                            "quantity": {
                                "counter_name": null,
                                "exclude_attached_object": false,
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
                                    "subtypes_all": ["desert"],
                                    "supertypes_all": [],
                                    "tapped": null,
                                    "token": null,
                                    "types_all": ["land"],
                                    "types_any": [],
                                    "zones": ["battlefield"]
                                },
                                "schema_version": 1,
                                "scope": "controller_zone"
                            },
                            "schema_version": 2
                        },
                        {
                            "amount": 1,
                            "counter_name": null,
                            "kind": "query_count_at_least",
                            "predicate": null,
                            "quantity": {
                                "counter_name": null,
                                "exclude_attached_object": false,
                                "exclude_source": false,
                                "mana_colors": [],
                                "multiplier": 1,
                                "offset": 0,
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
                                    "subtypes_all": ["desert"],
                                    "supertypes_all": [],
                                    "tapped": null,
                                    "token": false,
                                    "types_all": [],
                                    "types_any": [],
                                    "zones": ["graveyard"]
                                },
                                "reduction": "object_count",
                                "schema_version": 2,
                                "scope": "controller_zone"
                            },
                            "schema_version": 2
                        }
                    ]
                }
            }),
        );
        match lower_enter_self_qualifier(6, &desert_any).unwrap().unwrap().qualifier {
            EnterSelfQualifierSpec::AnyZoneCountAtLeast { terms } => assert_eq!(terms.len(), 2),
            other => panic!("unexpected qualifier: {other:?}"),
        }
    }

    #[test]
    fn lowers_spell_cast_paradox_origin_target_controllers_and_active_player() {
        let keeper = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "from", "op": "ne", "value": "hand"}
                ]
            }),
        );
        let keeper_spec = lower_spell_cast_qualifier(6, &keeper).unwrap().unwrap();
        assert_eq!(keeper_spec.caster, SpellCasterRelation::Controller);
        assert_eq!(keeper_spec.origin, Some(SpellOriginFilter::Ne { zone: Zone::Hand }));

        let prosper = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "physical_card", "op": "eq", "value": true},
                    {"field": "from", "op": "eq", "value": "exile"}
                ]
            }),
        );
        let prosper_spec = lower_spell_cast_qualifier(6, &prosper).unwrap().unwrap();
        assert_eq!(prosper_spec.physical_card, Some(true));
        assert_eq!(prosper_spec.origin, Some(SpellOriginFilter::Eq { zone: Zone::Exile }));

        let lost_damned = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {
                        "all": [
                            {"field": "from", "op": "truthy", "value": true},
                            {
                                "any": [
                                    {"field": "from", "op": "ne", "value": "hand"},
                                    {
                                        "all": [
                                            {"field": "owner", "op": "truthy", "value": true},
                                            {"field": "owner", "op": "ne", "value": "$source.controller"}
                                        ]
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }),
        );
        let lost_spec = lower_spell_cast_qualifier(6, &lost_damned).unwrap().unwrap();
        assert_eq!(
            lost_spec.origin,
            Some(SpellOriginFilter::NotFromHandOrNotOwnedByController)
        );

        let inkling = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                    {"field": "creature_target_controllers", "op": "count_gte", "value": 1}
                ]
            }),
        );
        let inkling_spec = lower_spell_cast_qualifier(6, &inkling).unwrap().unwrap();
        assert_eq!(
            inkling_spec.creature_target_controllers,
            Some(CreatureTargetControllerFilter::CountAtLeast { minimum: 1 })
        );

        let season = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {
                        "field": "creature_target_controllers",
                        "op": "contains_any",
                        "value": ["$source.controller"]
                    }
                ]
            }),
        );
        let season_spec = lower_spell_cast_qualifier(6, &season).unwrap().unwrap();
        assert_eq!(
            season_spec.creature_target_controllers,
            Some(CreatureTargetControllerFilter::ContainsAny {
                controllers: vec![PlayerRelation::Controller],
            })
        );

        let glademuse = make_ability(
            "spell.cast",
            &[],
            json!({"field": "controller", "op": "ne", "value": "$active_player"}),
        );
        let glade_spec = lower_spell_cast_qualifier(6, &glademuse).unwrap().unwrap();
        assert_eq!(
            glade_spec.active_player_relation,
            Some(ActivePlayerRelation::NotActivePlayer)
        );
    }

    #[test]
    fn lowers_qualified_spell_cast_number_chosen_annotation_kicked_and_x_cost() {
        let shadow = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {"field": "controller", "op": "ne", "value": "$source.controller"},
                    {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
                    {
                        "field": "qualified_spell_cast_number",
                        "op": "eq",
                        "query": {
                            "event": "spell_cast",
                            "excluded_types": ["creature"],
                            "reduction": "count",
                            "relation": "controller",
                            "schema_version": 1,
                            "types_all": [],
                            "types_any": []
                        },
                        "schema_version": 1,
                        "value": 1
                    }
                ]
            }),
        );
        let shadow_spec = lower_spell_cast_qualifier(6, &shadow).unwrap().unwrap();
        assert_eq!(shadow_spec.caster, SpellCasterRelation::Opponent);
        assert_eq!(shadow_spec.excluded_types, vec![CardType::Creature]);
        let q = shadow_spec.qualified_spell_cast_number.unwrap();
        assert_eq!(q.ordinal, 1);
        assert!(!q.negated);
        assert_eq!(q.query.excluded_types, vec![CardType::Creature]);

        let prism = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {"field": "source_annotation.chosen_color", "op": "in", "value": "$context.colors"},
                    {"field": "controller", "op": "eq", "value": "$source.controller"}
                ]
            }),
        );
        assert_eq!(
            lower_spell_cast_qualifier(6, &prism)
                .unwrap()
                .unwrap()
                .chosen_annotation,
            Some(SourceChosenAnnotationFilter::ChosenColorInSpellColors)
        );

        let door = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {
                        "field": "source_annotation.chosen_creature_type",
                        "op": "in",
                        "value": "$context.subtypes"
                    },
                    {"field": "controller", "op": "eq", "value": "$source.controller"}
                ]
            }),
        );
        assert_eq!(
            lower_spell_cast_qualifier(6, &door)
                .unwrap()
                .unwrap()
                .chosen_annotation,
            Some(SourceChosenAnnotationFilter::ChosenCreatureTypeInSpellSubtypes)
        );

        let roost = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "kicked", "op": "truthy", "value": true}
                ]
            }),
        );
        assert_eq!(lower_spell_cast_qualifier(6, &roost).unwrap().unwrap().kicked, Some(true));

        let lattice = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "has_x_cost", "op": "truthy", "value": true},
                    {"field": "caster_x_cost_spell_number", "op": "eq", "value": 1}
                ]
            }),
        );
        let lat_spec = lower_spell_cast_qualifier(6, &lattice).unwrap().unwrap();
        assert_eq!(lat_spec.has_x_cost, Some(true));
        assert_eq!(lat_spec.x_cost_spell_number, Some(1));

        // Fail closed on x_cost_spell_number without has_x_cost.
        let bad_x = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "caster_x_cost_spell_number", "op": "eq", "value": 1}
                ]
            }),
        );
        assert!(lower_spell_cast_qualifier(6, &bad_x).is_err());

        // Baseline spell.cast returns Ok(None) so existing lowering stays untouched.
        let baseline = make_ability(
            "spell.cast",
            &[],
            json!({"field": "controller", "op": "eq", "value": "$source.controller"}),
        );
        assert_eq!(lower_spell_cast_qualifier(6, &baseline).unwrap(), None);
    }

    #[test]
    fn lowers_sevinne_zenith_and_kalamax_edge_variants() {
        let sevinne = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                    {
                        "field": "qualified_spell_cast_number",
                        "op": "eq",
                        "query": {
                            "event": "spell_cast",
                            "excluded_types": [],
                            "origin": "graveyard",
                            "reduction": "count",
                            "relation": "controller",
                            "schema_version": 2,
                            "types_all": [],
                            "types_any": ["instant", "sorcery"]
                        },
                        "schema_version": 1,
                        "value": 1
                    },
                    {"field": "from", "op": "eq", "value": "graveyard"}
                ]
            }),
        );
        let sev_spec = lower_spell_cast_qualifier(6, &sevinne).unwrap().unwrap();
        assert_eq!(sev_spec.origin, Some(SpellOriginFilter::Eq { zone: Zone::Graveyard }));
        assert_eq!(
            sev_spec.qualified_spell_cast_number.unwrap().query.origin,
            Some(Zone::Graveyard)
        );

        let zenith = make_ability(
            "spell.cast",
            &[],
            json!({
                "field": "qualified_spell_cast_number",
                "minimum_colors": 2,
                "op": "eq",
                "query": {
                    "event": "spell_cast",
                    "excluded_types": [],
                    "reduction": "count",
                    "relation": "controller",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": []
                },
                "schema_version": 2,
                "value": 1
            }),
        );
        assert_eq!(
            lower_spell_cast_qualifier(6, &zenith)
                .unwrap()
                .unwrap()
                .qualified_spell_cast_number
                .unwrap()
                .minimum_colors,
            Some(2)
        );

        let kalamax = make_ability(
            "spell.cast",
            &[],
            json!({
                "all": [
                    {
                        "all": [
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "types", "op": "contains_any", "value": ["instant"]},
                            {
                                "field": "qualified_spell_cast_number",
                                "op": "eq",
                                "query": {
                                    "event": "spell_cast",
                                    "excluded_types": [],
                                    "reduction": "count",
                                    "relation": "controller",
                                    "schema_version": 1,
                                    "types_all": ["instant"],
                                    "types_any": []
                                },
                                "schema_version": 1,
                                "value": 1
                            }
                        ]
                    },
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": null,
                            "counter_name": null,
                            "kind": "source_matches_query",
                            "predicate": {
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
                                "state_predicate": {
                                    "counter_name": null,
                                    "entered_this_turn": false,
                                    "minimum_counter_count": null,
                                    "tapped": true
                                },
                                "subtypes_all": [],
                                "subtypes_any": [],
                                "supertypes_all": [],
                                "tapped": null,
                                "token": null,
                                "types_all": [],
                                "types_any": [],
                                "zones": ["battlefield"]
                            },
                            "quantity": null,
                            "schema_version": 2
                        }
                    }
                ]
            }),
        );
        assert_eq!(
            lower_spell_cast_qualifier(6, &kalamax)
                .unwrap()
                .unwrap()
                .source_tapped_required,
            Some(true)
        );
    }
}
