//! W8_HOOKLIST:
//! // Wave 8E (`w8_cast_perm_ext`) — additive zero-compile submodule covering
//! // five cast-permission / cast-restriction families audited from
//! // `np_project_v6_wave7_final/results.jsonl` and `corpus_enriched_jsonl`
//! // (83 blocked_native ability findings across 83 commander-legal cards):
//! //   1. `ability.static.self-cast-restriction.v1` (40 cards, 8 source_condition kinds)
//! //   2. `prowl` via `casting.alternative-cost.fixed-public.v1` (10 cards)
//! //   3. `web-slinging` via `casting.lifecycle.fixed-public.v1` (10 cards)
//! //   4. non-mana `Buyback` (`lifecycle.schema_version == 5`) (8 cards)
//! //   5. `permission.action.library-top-action.v1` filtered queries (15 cards)
//! //
//! // 1. In `lowering/mod.rs`:
//! //      `mod w8_cast_perm_ext;`
//! // 2. In `lowering/cast_permissions.rs`:
//! //      - `lower_self_cast_restriction` (~line 1623):
//! //          dispatch non-v4 `source_condition` payloads to
//! //          `super::w8_cast_perm_ext::parse_self_cast_restriction_ext(ctx.schema_version, checked)`
//! //      - `lower_fixed_alternative_cost` (~line 3044):
//! //          dispatch `condition.kind == "prowl"` to
//! //          `super::w8_cast_perm_ext::parse_prowl_alternative_cost(ctx.schema_version, raw)`
//! //      - `lower_fixed_lifecycle` (~line 1943, 1968):
//! //          dispatch `("buyback", Some(5))` to
//! //          `super::w8_cast_perm_ext::parse_nonmana_buyback_lifecycle(ctx.schema_version, raw)`
//! //          and `("web-slinging", Some(1))` to
//! //          `super::w8_cast_perm_ext::parse_web_slinging_lifecycle(ctx.schema_version, raw)`
//! //      - `lower_library_top_action` (~line 1512, 1518):
//! //          dispatch non-trivial `land_queries` / `spell_queries` arrays to
//! //          `super::w8_cast_perm_ext::parse_library_top_action_filter_ext(ctx.schema_version, checked)`
//! // 3. In `artifacts/cast_permissions.rs`:
//! //      - Add v6-gated variants to `CastRestriction` (8 variants corresponding
//! //        to `SelfCastRestrictionExtSpec`), `AlternativeCastCondition::Prowl`,
//! //        `CastPermission::WebSlinging`, non-mana additional costs on
//! //        `CastPermission::Buyback`, and union-branch support on
//! //        `TopOfLibraryFilter` (multi-branch `any_of` OR-queries).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::cast_permissions::{has_exact_keys, is_valid_instance_id};
use super::context::{
    LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_str, exact_u16,
    exact_u32, exact_u64, keyword_from_name,
};
use crate::game::artifacts::cast_permissions::TopOfLibraryFilter;
use crate::game::artifacts::{CardType, Keyword, ManaCost};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;

pub const SELF_CAST_RESTRICTION_HANDLER_ID: &str = "ability.static.self-cast-restriction.v1";
pub const FIXED_ALT_COST_HANDLER_ID: &str = "casting.alternative-cost.fixed-public.v1";
pub const FIXED_LIFECYCLE_HANDLER_ID: &str = "casting.lifecycle.fixed-public.v1";
pub const LIBRARY_TOP_ACTION_HANDLER_ID: &str = "permission.action.library-top-action.v1";

const CAST_RESTRICTION_EVENT: &str = "cast.restriction";
const CAST_COST_EVENT: &str = "cast.cost";
const ACTION_PERMISSION_EVENT: &str = "action.permission";

const MANA_ALL_KEYS: [&str; 7] = ["W", "U", "B", "R", "G", "C", "GENERIC"];
const MANA_COLOR_KEYS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];

const PREDICATE_KEYS: [&str; 16] = [
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "subtypes_all",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

const SELF_CAST_HANDLER_KEYS_WITH_VERSION: [&str; 5] = [
    "event",
    "handler_id",
    "intrinsic_condition_version",
    "schema_version",
    "source_condition",
];

const SELF_CAST_HANDLER_KEYS_NO_VERSION: [&str; 4] = [
    "event",
    "handler_id",
    "schema_version",
    "source_condition",
];

const PROWL_HANDLER_KEYS: [&str; 5] = [
    "alternative_cost",
    "event",
    "handler_id",
    "requires_complete_card_program",
    "schema_version",
];

const PROWL_ALT_COST_KEYS: [&str; 9] = [
    "ability_id",
    "additional_costs",
    "condition",
    "cost_text",
    "kind",
    "line_index",
    "mana_requirements",
    "oracle_line",
    "schema_version",
];

const PROWL_CONDITION_KEYS: [&str; 3] = ["basic_land_type", "kind", "schema_version"];

const WEB_SLINGING_HANDLER_KEYS: [&str; 5] = [
    "event",
    "handler_id",
    "lifecycle",
    "requires_complete_card_program",
    "schema_version",
];

const WEB_SLINGING_LIFECYCLE_KEYS: [&str; 7] = [
    "ability_id",
    "cost_text",
    "kind",
    "line_index",
    "mana_cost",
    "oracle_line",
    "schema_version",
];

const BUYBACK_V5_LIFECYCLE_KEYS: [&str; 10] = [
    "ability_id",
    "additional_costs",
    "cost_text",
    "counter_count",
    "exile_count",
    "kind",
    "line_index",
    "mana_cost",
    "oracle_line",
    "schema_version",
];

const LIBRARY_TOP_HANDLER_KEYS: [&str; 5] = [
    "event",
    "handler_id",
    "land_queries",
    "schema_version",
    "spell_queries",
];

// ---------------------------------------------------------------------------
// Shared strict parsing helpers
// ---------------------------------------------------------------------------

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_v6(schema_version: u16, family: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(err(format!(
            "{family} requires schema_version >= {MIN_W8_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))
}

fn get_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} is missing required key {key:?}")))
}

fn expect_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(err(format!(
            "{label} does not match expected closed key set {expected:?}"
        )));
    }
    Ok(())
}

fn expect_null(value: &Value, label: &str) -> LoweringResult<()> {
    if !value.is_null() {
        return Err(err(format!("{label} must be null")));
    }
    Ok(())
}

fn expect_trimmed_nonempty(value: &Value, label: &str) -> LoweringResult<String> {
    let s = exact_str(value, label)?;
    let trimmed = s.trim();
    if trimmed.is_empty() || trimmed != s {
        return Err(err(format!("{label} must be a non-empty trimmed string")));
    }
    Ok(s.to_string())
}

fn expect_opt_string(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        return Ok(None);
    }
    Ok(Some(expect_trimmed_nonempty(value, label)?))
}

fn expect_opt_bool(value: &Value, label: &str) -> LoweringResult<Option<bool>> {
    if value.is_null() {
        return Ok(None);
    }
    Ok(Some(exact_bool(value, label)?))
}

fn expect_string_vec(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let arr = value
        .as_array()
        .ok_or_else(|| err(format!("{label} must be a JSON array")))?;
    let mut out = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        out.push(expect_trimmed_nonempty(item, &format!("{label}[{idx}]"))?);
    }
    Ok(out)
}

fn expect_instance_id(value: &Value, label: &str) -> LoweringResult<String> {
    let raw = exact_str(value, label)?;
    if !is_valid_instance_id(raw) {
        return Err(err(format!("{label} has invalid instance_id: {raw:?}")));
    }
    Ok(raw.to_string())
}

fn expect_mana_cost(value: &Value, label: &str) -> LoweringResult<ManaCost> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(map, &MANA_ALL_KEYS, label)?;
    let generic = exact_u16(&map["GENERIC"], &format!("{label}.GENERIC"))?;
    let mut colored = [0u16; 6];
    for (idx, key) in MANA_COLOR_KEYS.iter().enumerate() {
        colored[idx] = exact_u16(&map[*key], &format!("{label}.{key}"))?;
    }
    Ok(ManaCost { generic, colored })
}

fn is_nonempty_trimmed(s: &str) -> bool {
    !s.is_empty() && s.trim() == s
}

fn is_normalized_lowercase_tokens(values: &[String]) -> bool {
    values.iter().enumerate().all(|(idx, value)| {
        !value.is_empty()
            && value.trim() == value.as_str()
            && value.chars().all(|c| !c.is_ascii_uppercase())
            && !values[..idx].contains(value)
    })
}

// ---------------------------------------------------------------------------
// Shared closed 16-key predicate snapshot
// ---------------------------------------------------------------------------

/// Strict validated mirror of the 16-key corpus predicate envelope used by
/// `self-cast-restriction.v1` (`query_count_at_least`), non-mana `Buyback`
/// (`zone_change`), and `permission.action.library-top-action.v1`.
#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CastPermPredicateSnapshot {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: Option<bool>,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

impl CastPermPredicateSnapshot {
    pub fn validate(&self) -> Result<(), &'static str> {
        if !is_normalized_lowercase_tokens(&self.excluded_types)
            || !is_normalized_lowercase_tokens(&self.keywords_all)
            || !is_normalized_lowercase_tokens(&self.subtypes_all)
            || !is_normalized_lowercase_tokens(&self.supertypes_all)
            || !is_normalized_lowercase_tokens(&self.types_all)
            || !is_normalized_lowercase_tokens(&self.types_any)
            || !is_normalized_lowercase_tokens(&self.zones)
        {
            return Err("predicate token lists must be unique trimmed lowercase strings");
        }
        if let Some(ctrl) = &self.controller {
            if !is_nonempty_trimmed(ctrl) {
                return Err("predicate.controller must be non-empty trimmed");
            }
        }
        if let Some(owner) = &self.owner {
            if !is_nonempty_trimmed(owner) {
                return Err("predicate.owner must be non-empty trimmed");
            }
        }
        if let Some(excl) = &self.exclude_ref {
            if !is_nonempty_trimmed(excl) {
                return Err("predicate.exclude_ref must be non-empty trimmed");
            }
        }
        Ok(())
    }

    pub fn has_any_filter(&self) -> bool {
        !self.colors_all.is_empty()
            || !self.colors_any.is_empty()
            || self.controller.is_some()
            || self.exclude_ref.is_some()
            || !self.excluded_types.is_empty()
            || self.include_phased_out
            || !self.keywords_all.is_empty()
            || self.known_to_actor.is_some()
            || self.owner.is_some()
            || !self.subtypes_all.is_empty()
            || !self.supertypes_all.is_empty()
            || self.tapped.is_some()
            || self.token.is_some()
            || !self.types_all.is_empty()
            || !self.types_any.is_empty()
            || !self.zones.is_empty()
    }
}

fn parse_predicate_snapshot(
    value: &Value,
    label: &str,
) -> LoweringResult<CastPermPredicateSnapshot> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(map, &PREDICATE_KEYS, label)?;
    let spec = CastPermPredicateSnapshot {
        colors_all: expect_string_vec(&map["colors_all"], &format!("{label}.colors_all"))?,
        colors_any: expect_string_vec(&map["colors_any"], &format!("{label}.colors_any"))?,
        controller: expect_opt_string(&map["controller"], &format!("{label}.controller"))?,
        exclude_ref: expect_opt_string(&map["exclude_ref"], &format!("{label}.exclude_ref"))?,
        excluded_types: expect_string_vec(
            &map["excluded_types"],
            &format!("{label}.excluded_types"),
        )?,
        include_phased_out: exact_bool(
            &map["include_phased_out"],
            &format!("{label}.include_phased_out"),
        )?,
        keywords_all: expect_string_vec(&map["keywords_all"], &format!("{label}.keywords_all"))?,
        known_to_actor: expect_opt_bool(&map["known_to_actor"], &format!("{label}.known_to_actor"))?,
        owner: expect_opt_string(&map["owner"], &format!("{label}.owner"))?,
        subtypes_all: expect_string_vec(&map["subtypes_all"], &format!("{label}.subtypes_all"))?,
        supertypes_all: expect_string_vec(
            &map["supertypes_all"],
            &format!("{label}.supertypes_all"),
        )?,
        tapped: expect_opt_bool(&map["tapped"], &format!("{label}.tapped"))?,
        token: expect_opt_bool(&map["token"], &format!("{label}.token"))?,
        types_all: expect_string_vec(&map["types_all"], &format!("{label}.types_all"))?,
        types_any: expect_string_vec(&map["types_any"], &format!("{label}.types_any"))?,
        zones: expect_string_vec(&map["zones"], &format!("{label}.zones"))?,
    };
    spec.validate().map_err(err)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 1. `ability.static.self-cast-restriction.v1` (40 cards, 8 condition kinds)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SelfCastPublicFact {
    CurrentDeclareBlockersStep,
    CurrentCombatAfterBlockers,
    CurrentCombatBeforeBlockers,
    FirstCombatBeforeAttackers,
    FirstCombatBeforeBlockers,
    FirstCombatBeforeDamage,
    FirstCombatAfterCombat,
    AnyCreatureDiedThisTurn,
}

impl SelfCastPublicFact {
    fn from_wire(value: &str) -> LoweringResult<Self> {
        match value {
            "current_declare_blockers_step" => Ok(Self::CurrentDeclareBlockersStep),
            "current_combat_after_blockers" => Ok(Self::CurrentCombatAfterBlockers),
            "current_combat_before_blockers" => Ok(Self::CurrentCombatBeforeBlockers),
            "first_combat_before_attackers" => Ok(Self::FirstCombatBeforeAttackers),
            "first_combat_before_blockers" => Ok(Self::FirstCombatBeforeBlockers),
            "first_combat_before_damage" => Ok(Self::FirstCombatBeforeDamage),
            "first_combat_after_combat" => Ok(Self::FirstCombatAfterCombat),
            "any_creature_died_this_turn" => Ok(Self::AnyCreatureDiedThisTurn),
            other => Err(err(format!(
                "self-cast restriction public_fact_at_least fact {other:?} is outside the closed family"
            ))),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CombatWindowTurn {
    Any,
    Opponent,
}

impl CombatWindowTurn {
    fn from_wire(value: &str) -> LoweringResult<Self> {
        match value {
            "any" => Ok(Self::Any),
            "opponent" => Ok(Self::Opponent),
            other => Err(err(format!(
                "self-cast restriction combat_window turn {other:?} is outside the closed family"
            ))),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SelfCastHistoryEvent {
    SpellCast,
    PlayerLostLife,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SelfCastHistoryReduction {
    Count,
    SumAmount,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SelfCastHistoryRelation {
    Controller,
    Opponents,
}

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SelfCastHistoryQuerySpec {
    pub schema_version: u64,
    pub event: SelfCastHistoryEvent,
    pub reduction: SelfCastHistoryReduction,
    pub relation: SelfCastHistoryRelation,
    pub spell_color: Option<String>,
    pub excluded_types: Vec<String>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
}

impl SelfCastHistoryQuerySpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        if !is_normalized_lowercase_tokens(&self.excluded_types)
            || !is_normalized_lowercase_tokens(&self.types_all)
            || !is_normalized_lowercase_tokens(&self.types_any)
        {
            return Err("history_query type lists must be unique trimmed lowercase strings");
        }
        match (self.event, self.schema_version) {
            (SelfCastHistoryEvent::SpellCast, 16) => {
                if self.reduction != SelfCastHistoryReduction::Count {
                    return Err("spell_cast history_query requires reduction 'count'");
                }
                if let Some(color) = &self.spell_color {
                    if !matches!(color.as_str(), "W" | "U" | "B" | "R" | "G" | "C") {
                        return Err("spell_cast history_query spell_color must be W/U/B/R/G/C");
                    }
                }
                Ok(())
            }
            (SelfCastHistoryEvent::PlayerLostLife, 6) => {
                if self.reduction != SelfCastHistoryReduction::SumAmount {
                    return Err("player_lost_life history_query requires reduction 'sum_amount'");
                }
                if self.relation != SelfCastHistoryRelation::Opponents {
                    return Err("player_lost_life history_query requires relation 'opponents'");
                }
                if self.spell_color.is_some() {
                    return Err("player_lost_life history_query must not carry spell_color");
                }
                Ok(())
            }
            _ => Err("history_query event/schema_version pair is outside the closed family"),
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SelfCastQuantitySpec {
    pub schema_version: u64,
    pub scope: String,
    pub counter_name: Option<String>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: CastPermPredicateSnapshot,
}

impl SelfCastQuantitySpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.schema_version != 1 {
            return Err("self-cast query quantity requires schema_version 1");
        }
        if self.scope != "controller_zone" {
            return Err("self-cast query quantity scope must be 'controller_zone'");
        }
        if self.counter_name.is_some() {
            return Err("self-cast query quantity counter_name must be null");
        }
        if self.query.zones.is_empty() {
            return Err("self-cast query quantity query.zones must be non-empty");
        }
        self.query.validate()
    }
}

/// Strict typed representation of the 8 previously unsupported
/// `ability.static.self-cast-restriction.v1` `source_condition` families.
#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum SelfCastRestrictionExtSpec {
    PublicFactAtLeast {
        intrinsic_condition_version: u64,
        fact: SelfCastPublicFact,
        amount: u32,
    },
    CombatWindow {
        intrinsic_condition_version: u64,
        turn: CombatWindowTurn,
    },
    ExcludeFirstThreeOwnTurns {
        intrinsic_condition_version: u64,
    },
    ControllerSpellCastCountAtLeast {
        amount: u32,
    },
    HistoryCountAtLeast {
        intrinsic_condition_version: u64,
        amount: u32,
        history_query: SelfCastHistoryQuerySpec,
    },
    ControllerTurn {
        intrinsic_condition_version: u64,
    },
    ControllerCombatWindow {
        intrinsic_condition_version: u64,
    },
    QueryCountAtLeast {
        intrinsic_condition_version: Option<u64>,
        amount: u32,
        quantity: SelfCastQuantitySpec,
    },
}

impl SelfCastRestrictionExtSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::PublicFactAtLeast {
                intrinsic_condition_version,
                amount,
                ..
            } => {
                if *intrinsic_condition_version != 2 {
                    return Err("public_fact_at_least requires intrinsic_condition_version 2");
                }
                if *amount == 0 {
                    return Err("public_fact_at_least amount must be >= 1");
                }
                Ok(())
            }
            Self::CombatWindow {
                intrinsic_condition_version,
                ..
            } => {
                if *intrinsic_condition_version != 6 {
                    return Err("combat_window requires intrinsic_condition_version 6");
                }
                Ok(())
            }
            Self::ExcludeFirstThreeOwnTurns {
                intrinsic_condition_version,
            } => {
                if *intrinsic_condition_version != 7 {
                    return Err(
                        "exclude_first_three_own_turns requires intrinsic_condition_version 7",
                    );
                }
                Ok(())
            }
            Self::ControllerSpellCastCountAtLeast { amount } => {
                if *amount == 0 {
                    return Err("controller_spell_cast_count_at_least amount must be >= 1");
                }
                Ok(())
            }
            Self::HistoryCountAtLeast {
                intrinsic_condition_version,
                amount,
                history_query,
            } => {
                if *intrinsic_condition_version != 2 {
                    return Err("history_count_at_least requires intrinsic_condition_version 2");
                }
                if *amount == 0 {
                    return Err("history_count_at_least amount must be >= 1");
                }
                history_query.validate()
            }
            Self::ControllerTurn {
                intrinsic_condition_version,
            } => {
                if *intrinsic_condition_version != 3 {
                    return Err("controller_turn requires intrinsic_condition_version 3");
                }
                Ok(())
            }
            Self::ControllerCombatWindow {
                intrinsic_condition_version,
            } => {
                if *intrinsic_condition_version != 5 {
                    return Err("controller_combat_window requires intrinsic_condition_version 5");
                }
                Ok(())
            }
            Self::QueryCountAtLeast {
                intrinsic_condition_version,
                amount,
                quantity,
            } => {
                if !matches!(intrinsic_condition_version, None | Some(2)) {
                    return Err(
                        "query_count_at_least intrinsic_condition_version must be absent or 2",
                    );
                }
                if *amount == 0 {
                    return Err("query_count_at_least amount must be >= 1");
                }
                quantity.validate()
            }
        }
    }
}

fn parse_history_query(value: &Value, label: &str) -> LoweringResult<SelfCastHistoryQuerySpec> {
    let map = expect_obj(value, label)?;
    let event_raw = exact_str(get_field(map, "event", label)?, &format!("{label}.event"))?;
    let (event, expected_keys): (SelfCastHistoryEvent, &[&str]) = match event_raw {
        "spell_cast" => (
            SelfCastHistoryEvent::SpellCast,
            &[
                "event",
                "excluded_types",
                "reduction",
                "relation",
                "schema_version",
                "spell_color",
                "types_all",
                "types_any",
            ],
        ),
        "player_lost_life" => (
            SelfCastHistoryEvent::PlayerLostLife,
            &[
                "event",
                "excluded_types",
                "reduction",
                "relation",
                "schema_version",
                "types_all",
                "types_any",
            ],
        ),
        other => {
            return Err(err(format!(
                "{label}.event {other:?} is outside the closed family"
            )));
        }
    };
    expect_exact_keys(map, expected_keys, label)?;
    let reduction = match exact_str(&map["reduction"], &format!("{label}.reduction"))? {
        "count" => SelfCastHistoryReduction::Count,
        "sum_amount" => SelfCastHistoryReduction::SumAmount,
        other => {
            return Err(err(format!(
                "{label}.reduction {other:?} is outside the closed family"
            )));
        }
    };
    let relation = match exact_str(&map["relation"], &format!("{label}.relation"))? {
        "controller" => SelfCastHistoryRelation::Controller,
        "opponents" => SelfCastHistoryRelation::Opponents,
        other => {
            return Err(err(format!(
                "{label}.relation {other:?} is outside the closed family"
            )));
        }
    };
    let spell_color = match map.get("spell_color") {
        Some(v) => Some(expect_trimmed_nonempty(v, &format!("{label}.spell_color"))?),
        None => None,
    };
    let spec = SelfCastHistoryQuerySpec {
        schema_version: exact_u64(&map["schema_version"], &format!("{label}.schema_version"))?,
        event,
        reduction,
        relation,
        spell_color,
        excluded_types: expect_string_vec(
            &map["excluded_types"],
            &format!("{label}.excluded_types"),
        )?,
        types_all: expect_string_vec(&map["types_all"], &format!("{label}.types_all"))?,
        types_any: expect_string_vec(&map["types_any"], &format!("{label}.types_any"))?,
    };
    spec.validate().map_err(err)?;
    Ok(spec)
}

fn parse_self_cast_quantity(value: &Value, label: &str) -> LoweringResult<SelfCastQuantitySpec> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(
        map,
        &[
            "counter_name",
            "exclude_attached_object",
            "exclude_source",
            "query",
            "schema_version",
            "scope",
        ],
        label,
    )?;
    let spec = SelfCastQuantitySpec {
        schema_version: exact_u64(&map["schema_version"], &format!("{label}.schema_version"))?,
        scope: expect_trimmed_nonempty(&map["scope"], &format!("{label}.scope"))?,
        counter_name: expect_opt_string(&map["counter_name"], &format!("{label}.counter_name"))?,
        exclude_attached_object: exact_bool(
            &map["exclude_attached_object"],
            &format!("{label}.exclude_attached_object"),
        )?,
        exclude_source: exact_bool(
            &map["exclude_source"],
            &format!("{label}.exclude_source"),
        )?,
        query: parse_predicate_snapshot(&map["query"], &format!("{label}.query"))?,
    };
    spec.validate().map_err(err)?;
    Ok(spec)
}

/// Strictly parse any of the 8 extended `ability.static.self-cast-restriction.v1`
/// handler payloads. Requires `schema_version >= 6`.
pub fn parse_self_cast_restriction_ext(
    schema_version: u16,
    handler: &Map<String, Value>,
) -> LoweringResult<SelfCastRestrictionExtSpec> {
    require_v6(schema_version, SELF_CAST_RESTRICTION_HANDLER_ID)?;

    if exact_str(
        get_field(handler, "handler_id", "self_cast_restriction")?,
        "self_cast_restriction.handler_id",
    )? != SELF_CAST_RESTRICTION_HANDLER_ID
    {
        return Err(err("unexpected handler_id for self-cast restriction ext"));
    }
    if exact_str(
        get_field(handler, "event", "self_cast_restriction")?,
        "self_cast_restriction.event",
    )? != CAST_RESTRICTION_EVENT
    {
        return Err(err("self-cast restriction ext requires event 'cast.restriction'"));
    }
    if exact_u64(
        get_field(handler, "schema_version", "self_cast_restriction")?,
        "self_cast_restriction.schema_version",
    )? != 1
    {
        return Err(err("self-cast restriction ext requires handler schema_version 1"));
    }

    let has_intrinsic_ver = handler.contains_key("intrinsic_condition_version");
    let intrinsic_ver = if has_intrinsic_ver {
        expect_exact_keys(
            handler,
            &SELF_CAST_HANDLER_KEYS_WITH_VERSION,
            "self_cast_restriction",
        )?;
        Some(exact_u64(
            &handler["intrinsic_condition_version"],
            "self_cast_restriction.intrinsic_condition_version",
        )?)
    } else {
        expect_exact_keys(
            handler,
            &SELF_CAST_HANDLER_KEYS_NO_VERSION,
            "self_cast_restriction",
        )?;
        None
    };

    let cond = expect_obj(
        &handler["source_condition"],
        "self_cast_restriction.source_condition",
    )?;
    let kind = exact_str(
        get_field(cond, "kind", "source_condition")?,
        "source_condition.kind",
    )?;
    let cond_ver = exact_u64(
        get_field(cond, "schema_version", "source_condition")?,
        "source_condition.schema_version",
    )?;

    let spec = match kind {
        "public_fact_at_least" => {
            if cond_ver != 4 {
                return Err(err(format!(
                    "public_fact_at_least requires source_condition.schema_version 4, got {cond_ver}"
                )));
            }
            expect_exact_keys(
                cond,
                &[
                    "amount",
                    "counter_name",
                    "fact",
                    "fact_parameter",
                    "kind",
                    "predicate",
                    "quantity",
                    "schema_version",
                ],
                "source_condition",
            )?;
            expect_null(&cond["counter_name"], "source_condition.counter_name")?;
            expect_null(&cond["fact_parameter"], "source_condition.fact_parameter")?;
            expect_null(&cond["predicate"], "source_condition.predicate")?;
            expect_null(&cond["quantity"], "source_condition.quantity")?;
            SelfCastRestrictionExtSpec::PublicFactAtLeast {
                intrinsic_condition_version: intrinsic_ver.ok_or_else(|| {
                    err("public_fact_at_least requires intrinsic_condition_version")
                })?,
                fact: SelfCastPublicFact::from_wire(exact_str(
                    &cond["fact"],
                    "source_condition.fact",
                )?)?,
                amount: exact_u32(&cond["amount"], "source_condition.amount")?,
            }
        }
        "combat_window" => {
            if cond_ver != 1 {
                return Err(err(format!(
                    "combat_window requires source_condition.schema_version 1, got {cond_ver}"
                )));
            }
            expect_exact_keys(cond, &["kind", "schema_version", "turn"], "source_condition")?;
            SelfCastRestrictionExtSpec::CombatWindow {
                intrinsic_condition_version: intrinsic_ver
                    .ok_or_else(|| err("combat_window requires intrinsic_condition_version"))?,
                turn: CombatWindowTurn::from_wire(exact_str(
                    &cond["turn"],
                    "source_condition.turn",
                )?)?,
            }
        }
        "exclude_first_three_own_turns" => {
            if cond_ver != 1 {
                return Err(err(format!(
                    "exclude_first_three_own_turns requires source_condition.schema_version 1, got {cond_ver}"
                )));
            }
            expect_exact_keys(cond, &["kind", "schema_version"], "source_condition")?;
            SelfCastRestrictionExtSpec::ExcludeFirstThreeOwnTurns {
                intrinsic_condition_version: intrinsic_ver.ok_or_else(|| {
                    err("exclude_first_three_own_turns requires intrinsic_condition_version")
                })?,
            }
        }
        "controller_spell_cast_count_at_least" => {
            if has_intrinsic_ver {
                return Err(err(
                    "controller_spell_cast_count_at_least must not carry intrinsic_condition_version",
                ));
            }
            if cond_ver != 1 {
                return Err(err(format!(
                    "controller_spell_cast_count_at_least requires source_condition.schema_version 1, got {cond_ver}"
                )));
            }
            expect_exact_keys(
                cond,
                &["amount", "counter_name", "kind", "schema_version"],
                "source_condition",
            )?;
            expect_null(&cond["counter_name"], "source_condition.counter_name")?;
            SelfCastRestrictionExtSpec::ControllerSpellCastCountAtLeast {
                amount: exact_u32(&cond["amount"], "source_condition.amount")?,
            }
        }
        "history_count_at_least" => {
            if cond_ver != 8 {
                return Err(err(format!(
                    "history_count_at_least requires source_condition.schema_version 8, got {cond_ver}"
                )));
            }
            expect_exact_keys(
                cond,
                &[
                    "amount",
                    "counter_name",
                    "history_query",
                    "kind",
                    "schema_version",
                ],
                "source_condition",
            )?;
            expect_null(&cond["counter_name"], "source_condition.counter_name")?;
            SelfCastRestrictionExtSpec::HistoryCountAtLeast {
                intrinsic_condition_version: intrinsic_ver.ok_or_else(|| {
                    err("history_count_at_least requires intrinsic_condition_version")
                })?,
                amount: exact_u32(&cond["amount"], "source_condition.amount")?,
                history_query: parse_history_query(
                    &cond["history_query"],
                    "source_condition.history_query",
                )?,
            }
        }
        "controller_turn" => {
            if cond_ver != 1 {
                return Err(err(format!(
                    "controller_turn requires source_condition.schema_version 1, got {cond_ver}"
                )));
            }
            expect_exact_keys(
                cond,
                &["amount", "counter_name", "kind", "schema_version"],
                "source_condition",
            )?;
            expect_null(&cond["amount"], "source_condition.amount")?;
            expect_null(&cond["counter_name"], "source_condition.counter_name")?;
            SelfCastRestrictionExtSpec::ControllerTurn {
                intrinsic_condition_version: intrinsic_ver
                    .ok_or_else(|| err("controller_turn requires intrinsic_condition_version"))?,
            }
        }
        "controller_combat_window" => {
            if cond_ver != 1 {
                return Err(err(format!(
                    "controller_combat_window requires source_condition.schema_version 1, got {cond_ver}"
                )));
            }
            expect_exact_keys(cond, &["kind", "schema_version"], "source_condition")?;
            SelfCastRestrictionExtSpec::ControllerCombatWindow {
                intrinsic_condition_version: intrinsic_ver.ok_or_else(|| {
                    err("controller_combat_window requires intrinsic_condition_version")
                })?,
            }
        }
        "query_count_at_least" => {
            if cond_ver != 2 {
                return Err(err(format!(
                    "query_count_at_least requires source_condition.schema_version 2, got {cond_ver}"
                )));
            }
            expect_exact_keys(
                cond,
                &[
                    "amount",
                    "counter_name",
                    "kind",
                    "predicate",
                    "quantity",
                    "schema_version",
                ],
                "source_condition",
            )?;
            expect_null(&cond["counter_name"], "source_condition.counter_name")?;
            expect_null(&cond["predicate"], "source_condition.predicate")?;
            SelfCastRestrictionExtSpec::QueryCountAtLeast {
                intrinsic_condition_version: intrinsic_ver,
                amount: exact_u32(&cond["amount"], "source_condition.amount")?,
                quantity: parse_self_cast_quantity(
                    &cond["quantity"],
                    "source_condition.quantity",
                )?,
            }
        }
        other => {
            return Err(err(format!(
                "self-cast restriction source_condition {other:?} is outside the closed w8e family"
            )));
        }
    };

    spec.validate().map_err(err)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. `prowl` alternative cost (10 cards)
// ---------------------------------------------------------------------------

/// Strict typed specification for Prowl alternative casting cost (CR 702.76a).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ProwlAlternativeCostSpec {
    pub ability_id: String,
    pub line_index: u32,
    pub cost_text: String,
    pub oracle_line: String,
    pub mana_cost: ManaCost,
}

impl ProwlAlternativeCostSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        if !is_valid_instance_id(&self.ability_id) {
            return Err("prowl ability_id must be a valid identifier");
        }
        if !is_nonempty_trimmed(&self.cost_text) {
            return Err("prowl cost_text must be a non-empty trimmed string");
        }
        if !is_nonempty_trimmed(&self.oracle_line) {
            return Err("prowl oracle_line must be a non-empty trimmed string");
        }
        Ok(())
    }
}

/// Strictly parse a Prowl `casting.alternative-cost.fixed-public.v1` handler.
/// Requires `schema_version >= 6`.
pub fn parse_prowl_alternative_cost(
    schema_version: u16,
    handler: &Map<String, Value>,
) -> LoweringResult<ProwlAlternativeCostSpec> {
    require_v6(schema_version, "casting.alternative-cost.prowl")?;
    expect_exact_keys(handler, &PROWL_HANDLER_KEYS, "prowl.handler")?;

    if exact_str(&handler["handler_id"], "prowl.handler.handler_id")? != FIXED_ALT_COST_HANDLER_ID {
        return Err(err("unexpected handler_id for prowl alternative cost"));
    }
    if exact_str(&handler["event"], "prowl.handler.event")? != CAST_COST_EVENT {
        return Err(err("prowl handler requires event 'cast.cost'"));
    }
    if exact_u64(&handler["schema_version"], "prowl.handler.schema_version")? != 1 {
        return Err(err("prowl handler requires schema_version 1"));
    }
    if !exact_bool(
        &handler["requires_complete_card_program"],
        "prowl.handler.requires_complete_card_program",
    )? {
        return Err(err("prowl handler requires requires_complete_card_program == true"));
    }

    let alt = expect_obj(&handler["alternative_cost"], "prowl.alternative_cost")?;
    expect_exact_keys(alt, &PROWL_ALT_COST_KEYS, "prowl.alternative_cost")?;
    if exact_str(&alt["kind"], "prowl.alternative_cost.kind")? != "prowl" {
        return Err(err("prowl alternative_cost.kind must be 'prowl'"));
    }
    if exact_u64(
        &alt["schema_version"],
        "prowl.alternative_cost.schema_version",
    )? != 1
    {
        return Err(err("prowl alternative_cost.schema_version must be 1"));
    }
    let additional = alt["additional_costs"]
        .as_array()
        .ok_or_else(|| err("prowl alternative_cost.additional_costs must be an array"))?;
    if !additional.is_empty() {
        return Err(err("prowl alternative_cost.additional_costs must be empty"));
    }

    let cond = expect_obj(&alt["condition"], "prowl.alternative_cost.condition")?;
    expect_exact_keys(cond, &PROWL_CONDITION_KEYS, "prowl.alternative_cost.condition")?;
    if exact_str(&cond["kind"], "prowl.condition.kind")? != "prowl" {
        return Err(err("prowl condition.kind must be 'prowl'"));
    }
    if exact_u64(&cond["schema_version"], "prowl.condition.schema_version")? != 1 {
        return Err(err("prowl condition.schema_version must be 1"));
    }
    expect_null(&cond["basic_land_type"], "prowl.condition.basic_land_type")?;

    let spec = ProwlAlternativeCostSpec {
        ability_id: expect_instance_id(&alt["ability_id"], "prowl.alternative_cost.ability_id")?,
        line_index: exact_u32(&alt["line_index"], "prowl.alternative_cost.line_index")?,
        cost_text: expect_trimmed_nonempty(&alt["cost_text"], "prowl.alternative_cost.cost_text")?,
        oracle_line: expect_trimmed_nonempty(
            &alt["oracle_line"],
            "prowl.alternative_cost.oracle_line",
        )?,
        mana_cost: expect_mana_cost(
            &alt["mana_requirements"],
            "prowl.alternative_cost.mana_requirements",
        )?,
    };
    spec.validate().map_err(err)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 3. `web-slinging` lifecycle (10 cards)
// ---------------------------------------------------------------------------

/// Strict typed specification for Web-slinging alternative casting lifecycle
/// (cast for reduced mana cost plus returning a tapped creature you control to
/// its owner's hand).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct WebSlingingLifecycleSpec {
    pub ability_id: String,
    pub line_index: u32,
    pub cost_text: String,
    pub oracle_line: String,
    pub mana_cost: ManaCost,
    /// Always true for closed `web-slinging` v1 (return a tapped creature you control).
    pub return_tapped_creature_to_hand: bool,
}

impl WebSlingingLifecycleSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        if !is_valid_instance_id(&self.ability_id) {
            return Err("web-slinging ability_id must be a valid identifier");
        }
        if !is_nonempty_trimmed(&self.cost_text) {
            return Err("web-slinging cost_text must be a non-empty trimmed string");
        }
        if !is_nonempty_trimmed(&self.oracle_line) {
            return Err("web-slinging oracle_line must be a non-empty trimmed string");
        }
        if !self.return_tapped_creature_to_hand {
            return Err("web-slinging requires return_tapped_creature_to_hand == true");
        }
        Ok(())
    }
}

/// Strictly parse a `web-slinging` `casting.lifecycle.fixed-public.v1` handler.
/// Requires `schema_version >= 6`.
pub fn parse_web_slinging_lifecycle(
    schema_version: u16,
    handler: &Map<String, Value>,
) -> LoweringResult<WebSlingingLifecycleSpec> {
    require_v6(schema_version, "casting.lifecycle.web-slinging")?;
    expect_exact_keys(handler, &WEB_SLINGING_HANDLER_KEYS, "web_slinging.handler")?;

    if exact_str(&handler["handler_id"], "web_slinging.handler.handler_id")?
        != FIXED_LIFECYCLE_HANDLER_ID
    {
        return Err(err("unexpected handler_id for web-slinging lifecycle"));
    }
    if exact_str(&handler["event"], "web_slinging.handler.event")? != CAST_COST_EVENT {
        return Err(err("web-slinging handler requires event 'cast.cost'"));
    }
    if exact_u64(
        &handler["schema_version"],
        "web_slinging.handler.schema_version",
    )? != 1
    {
        return Err(err("web-slinging handler requires schema_version 1"));
    }
    if !exact_bool(
        &handler["requires_complete_card_program"],
        "web_slinging.handler.requires_complete_card_program",
    )? {
        return Err(err(
            "web-slinging handler requires requires_complete_card_program == true",
        ));
    }

    let lc = expect_obj(&handler["lifecycle"], "web_slinging.lifecycle")?;
    expect_exact_keys(lc, &WEB_SLINGING_LIFECYCLE_KEYS, "web_slinging.lifecycle")?;
    if exact_str(&lc["kind"], "web_slinging.lifecycle.kind")? != "web-slinging" {
        return Err(err("web-slinging lifecycle.kind must be 'web-slinging'"));
    }
    if exact_u64(
        &lc["schema_version"],
        "web_slinging.lifecycle.schema_version",
    )? != 1
    {
        return Err(err("web-slinging lifecycle.schema_version must be 1"));
    }

    let spec = WebSlingingLifecycleSpec {
        ability_id: expect_instance_id(&lc["ability_id"], "web_slinging.lifecycle.ability_id")?,
        line_index: exact_u32(&lc["line_index"], "web_slinging.lifecycle.line_index")?,
        cost_text: expect_trimmed_nonempty(&lc["cost_text"], "web_slinging.lifecycle.cost_text")?,
        oracle_line: expect_trimmed_nonempty(
            &lc["oracle_line"],
            "web_slinging.lifecycle.oracle_line",
        )?,
        mana_cost: expect_mana_cost(&lc["mana_cost"], "web_slinging.lifecycle.mana_cost")?,
        return_tapped_creature_to_hand: true,
    };
    spec.validate().map_err(err)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. Non-mana `Buyback` (`lifecycle.schema_version == 5`, 8 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BuybackZoneOperation {
    SacrificeOne,
    DiscardOne,
}

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum BuybackAdditionalCostSpec {
    ZoneChange {
        choice_field: String,
        operation: BuybackZoneOperation,
        count: u32,
        predicate: CastPermPredicateSnapshot,
    },
    FixedLifePayment {
        amount: u32,
    },
    RandomDiscard {
        count: u32,
    },
}

impl BuybackAdditionalCostSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::ZoneChange {
                choice_field,
                operation,
                count,
                predicate,
            } => {
                if *count == 0 {
                    return Err("buyback zone_change count must be >= 1");
                }
                match (operation, choice_field.as_str()) {
                    (BuybackZoneOperation::SacrificeOne, "sacrifice_cards")
                    | (BuybackZoneOperation::DiscardOne, "discard_cards") => {}
                    _ => {
                        return Err(
                            "buyback zone_change choice_field must match operation (sacrifice_cards/discard_cards)",
                        );
                    }
                }
                if predicate.zones.is_empty() {
                    return Err("buyback zone_change predicate.zones must be non-empty");
                }
                predicate.validate()
            }
            Self::FixedLifePayment { amount } => {
                if *amount == 0 {
                    return Err("buyback fixed_life_payment amount must be >= 1");
                }
                Ok(())
            }
            Self::RandomDiscard { count } => {
                if *count == 0 {
                    return Err("buyback random_discard count must be >= 1");
                }
                Ok(())
            }
        }
    }
}

/// Strict typed specification for non-mana Buyback (`lifecycle.schema_version == 5`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NonmanaBuybackLifecycleSpec {
    pub ability_id: String,
    pub line_index: u32,
    pub cost_text: String,
    pub oracle_line: String,
    pub mana_cost: ManaCost,
    pub additional_costs: Vec<BuybackAdditionalCostSpec>,
}

impl NonmanaBuybackLifecycleSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        if !is_valid_instance_id(&self.ability_id) {
            return Err("nonmana buyback ability_id must be a valid identifier");
        }
        if !is_nonempty_trimmed(&self.cost_text) {
            return Err("nonmana buyback cost_text must be a non-empty trimmed string");
        }
        if !is_nonempty_trimmed(&self.oracle_line) {
            return Err("nonmana buyback oracle_line must be a non-empty trimmed string");
        }
        if self.additional_costs.is_empty() {
            return Err("nonmana buyback requires at least one additional_cost");
        }
        for cost in &self.additional_costs {
            cost.validate()?;
        }
        Ok(())
    }
}

fn parse_buyback_additional_cost(
    value: &Value,
    label: &str,
) -> LoweringResult<BuybackAdditionalCostSpec> {
    let map = expect_obj(value, label)?;
    let kind = exact_str(get_field(map, "kind", label)?, &format!("{label}.kind"))?;
    let spec = match kind {
        "zone_change" => {
            expect_exact_keys(
                map,
                &["choice_field", "count", "kind", "operation", "predicate", "schema_version"],
                label,
            )?;
            if exact_u64(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            let operation = match exact_str(&map["operation"], &format!("{label}.operation"))? {
                "sacrifice_one" => BuybackZoneOperation::SacrificeOne,
                "discard_one" => BuybackZoneOperation::DiscardOne,
                other => {
                    return Err(err(format!(
                        "{label}.operation {other:?} is outside the closed buyback family"
                    )));
                }
            };
            BuybackAdditionalCostSpec::ZoneChange {
                choice_field: expect_trimmed_nonempty(
                    &map["choice_field"],
                    &format!("{label}.choice_field"),
                )?,
                operation,
                count: exact_u32(&map["count"], &format!("{label}.count"))?,
                predicate: parse_predicate_snapshot(
                    &map["predicate"],
                    &format!("{label}.predicate"),
                )?,
            }
        }
        "fixed_life_payment" => {
            expect_exact_keys(map, &["amount", "kind", "schema_version"], label)?;
            if exact_u64(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            BuybackAdditionalCostSpec::FixedLifePayment {
                amount: exact_u32(&map["amount"], &format!("{label}.amount"))?,
            }
        }
        "random_discard" => {
            expect_exact_keys(map, &["count", "kind", "schema_version"], label)?;
            if exact_u64(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            BuybackAdditionalCostSpec::RandomDiscard {
                count: exact_u32(&map["count"], &format!("{label}.count"))?,
            }
        }
        other => {
            return Err(err(format!(
                "buyback additional_cost kind {other:?} is outside the closed v5 family"
            )));
        }
    };
    spec.validate().map_err(err)?;
    Ok(spec)
}

/// Strictly parse a non-mana Buyback (`lifecycle.schema_version == 5`) handler.
/// Requires `schema_version >= 6`.
pub fn parse_nonmana_buyback_lifecycle(
    schema_version: u16,
    handler: &Map<String, Value>,
) -> LoweringResult<NonmanaBuybackLifecycleSpec> {
    require_v6(schema_version, "casting.lifecycle.buyback.v5")?;
    expect_exact_keys(handler, &WEB_SLINGING_HANDLER_KEYS, "buyback_v5.handler")?;

    if exact_str(&handler["handler_id"], "buyback_v5.handler.handler_id")?
        != FIXED_LIFECYCLE_HANDLER_ID
    {
        return Err(err("unexpected handler_id for non-mana buyback lifecycle"));
    }
    if exact_str(&handler["event"], "buyback_v5.handler.event")? != CAST_COST_EVENT {
        return Err(err("non-mana buyback handler requires event 'cast.cost'"));
    }
    if exact_u64(
        &handler["schema_version"],
        "buyback_v5.handler.schema_version",
    )? != 1
    {
        return Err(err("non-mana buyback handler requires schema_version 1"));
    }
    if !exact_bool(
        &handler["requires_complete_card_program"],
        "buyback_v5.handler.requires_complete_card_program",
    )? {
        return Err(err(
            "non-mana buyback handler requires requires_complete_card_program == true",
        ));
    }

    let lc = expect_obj(&handler["lifecycle"], "buyback_v5.lifecycle")?;
    expect_exact_keys(lc, &BUYBACK_V5_LIFECYCLE_KEYS, "buyback_v5.lifecycle")?;
    if exact_str(&lc["kind"], "buyback_v5.lifecycle.kind")? != "buyback" {
        return Err(err("non-mana buyback lifecycle.kind must be 'buyback'"));
    }
    if exact_u64(
        &lc["schema_version"],
        "buyback_v5.lifecycle.schema_version",
    )? != 5
    {
        return Err(err("non-mana buyback lifecycle.schema_version must be 5"));
    }
    expect_null(&lc["counter_count"], "buyback_v5.lifecycle.counter_count")?;
    expect_null(&lc["exile_count"], "buyback_v5.lifecycle.exile_count")?;

    let raw_costs = lc["additional_costs"]
        .as_array()
        .ok_or_else(|| err("buyback_v5.lifecycle.additional_costs must be an array"))?;
    let mut additional_costs = Vec::with_capacity(raw_costs.len());
    for (idx, item) in raw_costs.iter().enumerate() {
        additional_costs.push(parse_buyback_additional_cost(
            item,
            &format!("buyback_v5.lifecycle.additional_costs[{idx}]"),
        )?);
    }

    let spec = NonmanaBuybackLifecycleSpec {
        ability_id: expect_instance_id(&lc["ability_id"], "buyback_v5.lifecycle.ability_id")?,
        line_index: exact_u32(&lc["line_index"], "buyback_v5.lifecycle.line_index")?,
        cost_text: expect_trimmed_nonempty(&lc["cost_text"], "buyback_v5.lifecycle.cost_text")?,
        oracle_line: expect_trimmed_nonempty(
            &lc["oracle_line"],
            "buyback_v5.lifecycle.oracle_line",
        )?,
        mana_cost: expect_mana_cost(&lc["mana_cost"], "buyback_v5.lifecycle.mana_cost")?,
        additional_costs,
    };
    spec.validate().map_err(err)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. `permission.action.library-top-action.v1` filters (15 cards)
// ---------------------------------------------------------------------------

/// One validated query branch inside `land_queries` or `spell_queries`.
#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryTopQueryBranch {
    pub types_all: Vec<CardType>,
    pub types_any: Vec<CardType>,
    pub excluded_types: Vec<CardType>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub keywords_all: Vec<Keyword>,
}

impl LibraryTopQueryBranch {
    pub fn validate(&self) -> Result<(), &'static str> {
        if !is_normalized_lowercase_tokens(&self.subtypes_all)
            || !is_normalized_lowercase_tokens(&self.supertypes_all)
        {
            return Err(
                "library-top-action subtypes_all/supertypes_all must be unique trimmed lowercase strings",
            );
        }
        if self.types_all.is_empty()
            && self.types_any.is_empty()
            && self.excluded_types.is_empty()
            && self.subtypes_all.is_empty()
            && self.supertypes_all.is_empty()
            && self.keywords_all.is_empty()
        {
            return Err("library-top-action query branch must carry at least one filter");
        }
        Ok(())
    }

    /// Lower a single spell query branch directly to `TopOfLibraryFilter::Filtered`.
    pub fn to_single_spell_filter(&self) -> Result<TopOfLibraryFilter, &'static str> {
        self.validate()?;
        let filter = TopOfLibraryFilter::Filtered {
            types_all: self.types_all.clone(),
            types_any: self.types_any.clone(),
            subtypes_all: self.subtypes_all.clone(),
            subtypes_any: Vec::new(),
            supertypes_all: self.supertypes_all.clone(),
            keywords_all: self.keywords_all.clone(),
            keywords_any: Vec::new(),
            allow_lands: false,
            exclude_lands: self.excluded_types.contains(&CardType::Land),
            historic: false,
        };
        filter.validate()?;
        Ok(filter)
    }
}

/// Strict typed specification for extended `permission.action.library-top-action.v1`
/// payloads carrying multi-branch OR-unions, subtypes, supertypes, keywords, or
/// extra `excluded_types` (e.g. noncreature nonland spells).
#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryTopActionFilterExtSpec {
    pub land_branches: Vec<LibraryTopQueryBranch>,
    pub spell_branches: Vec<LibraryTopQueryBranch>,
}

impl LibraryTopActionFilterExtSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.land_branches.is_empty() && self.spell_branches.is_empty() {
            return Err("library-top-action requires at least one land or spell query branch");
        }
        for branch in &self.land_branches {
            branch.validate()?;
            if !branch.types_all.contains(&CardType::Land) {
                return Err("library-top-action land_queries branch must include CardType::Land");
            }
        }
        for branch in &self.spell_branches {
            branch.validate()?;
            if !branch.excluded_types.contains(&CardType::Land) {
                return Err("library-top-action spell_queries branch must exclude CardType::Land");
            }
        }
        Ok(())
    }

    /// Lower directly to `TopOfLibraryFilter::Filtered` when the permission is
    /// a single non-compound spell branch (no `land_branches`, exactly one
    /// `spell_branches` entry with only `excluded_types == [Land]`).
    pub fn try_lower_single_filtered(&self) -> Option<TopOfLibraryFilter> {
        if !self.land_branches.is_empty() || self.spell_branches.len() != 1 {
            return None;
        }
        let branch = &self.spell_branches[0];
        if branch.excluded_types.len() != 1 || branch.excluded_types[0] != CardType::Land {
            return None;
        }
        branch.to_single_spell_filter().ok()
    }
}

fn parse_card_types(names: &[String], label: &str) -> LoweringResult<Vec<CardType>> {
    let mut out = Vec::with_capacity(names.len());
    for (idx, name) in names.iter().enumerate() {
        let ct = card_type_from_name(name).ok_or_else(|| {
            err(format!("{label}[{idx}] unknown card type {name:?}"))
        })?;
        out.push(ct);
    }
    Ok(out)
}

fn parse_keywords(names: &[String], label: &str) -> LoweringResult<Vec<Keyword>> {
    let mut out = Vec::with_capacity(names.len());
    for (idx, name) in names.iter().enumerate() {
        let kw = keyword_from_name(name).ok_or_else(|| {
            err(format!("{label}[{idx}] unknown keyword {name:?}"))
        })?;
        out.push(kw);
    }
    Ok(out)
}

fn parse_library_top_branch(value: &Value, label: &str) -> LoweringResult<LibraryTopQueryBranch> {
    let snap = parse_predicate_snapshot(value, label)?;
    if !snap.colors_all.is_empty()
        || !snap.colors_any.is_empty()
        || snap.controller.is_some()
        || snap.exclude_ref.is_some()
        || snap.include_phased_out
        || snap.known_to_actor.is_some()
        || snap.owner.is_some()
        || snap.tapped.is_some()
        || snap.token.is_some()
        || !snap.zones.is_empty()
    {
        return Err(err(format!(
            "{label} carries unsupported predicate field outside library-top-action filter closure"
        )));
    }
    let branch = LibraryTopQueryBranch {
        types_all: parse_card_types(&snap.types_all, &format!("{label}.types_all"))?,
        types_any: parse_card_types(&snap.types_any, &format!("{label}.types_any"))?,
        excluded_types: parse_card_types(&snap.excluded_types, &format!("{label}.excluded_types"))?,
        subtypes_all: snap.subtypes_all,
        supertypes_all: snap.supertypes_all,
        keywords_all: parse_keywords(&snap.keywords_all, &format!("{label}.keywords_all"))?,
    };
    branch.validate().map_err(err)?;
    Ok(branch)
}

/// Strictly parse an extended `permission.action.library-top-action.v1` handler
/// containing filtered or multi-branch `land_queries` / `spell_queries`.
/// Requires `schema_version >= 6`.
pub fn parse_library_top_action_filter_ext(
    schema_version: u16,
    handler: &Map<String, Value>,
) -> LoweringResult<LibraryTopActionFilterExtSpec> {
    require_v6(schema_version, LIBRARY_TOP_ACTION_HANDLER_ID)?;
    expect_exact_keys(handler, &LIBRARY_TOP_HANDLER_KEYS, "library_top_action")?;

    if exact_str(&handler["handler_id"], "library_top_action.handler_id")?
        != LIBRARY_TOP_ACTION_HANDLER_ID
    {
        return Err(err("unexpected handler_id for library-top-action"));
    }
    if exact_str(&handler["event"], "library_top_action.event")? != ACTION_PERMISSION_EVENT {
        return Err(err("library-top-action requires event 'action.permission'"));
    }
    if exact_u64(&handler["schema_version"], "library_top_action.schema_version")? != 1 {
        return Err(err("library-top-action requires schema_version 1"));
    }

    let raw_lands = handler["land_queries"]
        .as_array()
        .ok_or_else(|| err("library-top-action land_queries must be an array"))?;
    let raw_spells = handler["spell_queries"]
        .as_array()
        .ok_or_else(|| err("library-top-action spell_queries must be an array"))?;

    let mut land_branches = Vec::with_capacity(raw_lands.len());
    for (idx, item) in raw_lands.iter().enumerate() {
        land_branches.push(parse_library_top_branch(
            item,
            &format!("library_top_action.land_queries[{idx}]"),
        )?);
    }

    let mut spell_branches = Vec::with_capacity(raw_spells.len());
    for (idx, item) in raw_spells.iter().enumerate() {
        spell_branches.push(parse_library_top_branch(
            item,
            &format!("library_top_action.spell_queries[{idx}]"),
        )?);
    }

    let spec = LibraryTopActionFilterExtSpec {
        land_branches,
        spell_branches,
    };
    spec.validate().map_err(err)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn self_cast_restriction_variants_and_v6_gate() {
        let public_fact = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 2,
            "schema_version": 1,
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "fact": "current_declare_blockers_step",
                "fact_parameter": null,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            }
        });
        assert!(parse_self_cast_restriction_ext(5, public_fact.as_object().unwrap()).is_err());
        let parsed = parse_self_cast_restriction_ext(6, public_fact.as_object().unwrap()).unwrap();
        assert_eq!(
            parsed,
            SelfCastRestrictionExtSpec::PublicFactAtLeast {
                intrinsic_condition_version: 2,
                fact: SelfCastPublicFact::CurrentDeclareBlockersStep,
                amount: 1,
            }
        );

        let combat_window = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 6,
            "schema_version": 1,
            "source_condition": {
                "kind": "combat_window",
                "schema_version": 1,
                "turn": "opponent"
            }
        });
        assert_eq!(
            parse_self_cast_restriction_ext(6, combat_window.as_object().unwrap()).unwrap(),
            SelfCastRestrictionExtSpec::CombatWindow {
                intrinsic_condition_version: 6,
                turn: CombatWindowTurn::Opponent,
            }
        );

        let history_spell = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 2,
            "schema_version": 1,
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "event": "spell_cast",
                    "excluded_types": [],
                    "reduction": "count",
                    "relation": "controller",
                    "schema_version": 16,
                    "spell_color": "G",
                    "types_all": [],
                    "types_any": []
                },
                "kind": "history_count_at_least",
                "schema_version": 8
            }
        });
        assert!(parse_self_cast_restriction_ext(6, history_spell.as_object().unwrap()).is_ok());

        let query_count = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 2,
            "schema_version": 1,
            "source_condition": {
                "amount": 2,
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
                        "subtypes_all": ["vampire"],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            }
        });
        assert!(parse_self_cast_restriction_ext(6, query_count.as_object().unwrap()).is_ok());

        let bad_fact = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 2,
            "schema_version": 1,
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "fact": "made_up_fact",
                "fact_parameter": null,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            }
        });
        assert!(parse_self_cast_restriction_ext(6, bad_fact.as_object().unwrap()).is_err());
    }

    #[test]
    fn prowl_alternative_cost_parses_and_validates() {
        let payload = json!({
            "alternative_cost": {
                "ability_id": "ab1",
                "additional_costs": [],
                "condition": {
                    "basic_land_type": null,
                    "kind": "prowl",
                    "schema_version": 1
                },
                "cost_text": "{3}{U}",
                "kind": "prowl",
                "line_index": 0,
                "mana_requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 1, "W": 0},
                "oracle_line": "Prowl {3}{U}",
                "schema_version": 1
            },
            "event": "cast.cost",
            "handler_id": "casting.alternative-cost.fixed-public.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        assert!(parse_prowl_alternative_cost(5, payload.as_object().unwrap()).is_err());
        let spec = parse_prowl_alternative_cost(6, payload.as_object().unwrap()).unwrap();
        assert_eq!(spec.mana_cost, ManaCost { generic: 3, colored: [0, 1, 0, 0, 0, 0] });
    }

    #[test]
    fn web_slinging_lifecycle_parses_and_rejects_bad_keys() {
        let payload = json!({
            "event": "cast.cost",
            "handler_id": "casting.lifecycle.fixed-public.v1",
            "lifecycle": {
                "ability_id": "ab1",
                "cost_text": "{R}{G}",
                "kind": "web-slinging",
                "line_index": 0,
                "mana_cost": {"B": 0, "C": 0, "G": 1, "GENERIC": 0, "R": 1, "U": 0, "W": 0},
                "oracle_line": "Web-slinging {R}{G}",
                "schema_version": 1
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let spec = parse_web_slinging_lifecycle(6, payload.as_object().unwrap()).unwrap();
        assert!(spec.return_tapped_creature_to_hand);
        assert_eq!(spec.mana_cost, ManaCost { generic: 0, colored: [0, 0, 0, 1, 1, 0] });

        let mut bad = payload.clone();
        bad["lifecycle"].as_object_mut().unwrap().insert("extra".to_string(), json!(1));
        assert!(parse_web_slinging_lifecycle(6, bad.as_object().unwrap()).is_err());
    }

    #[test]
    fn nonmana_buyback_parses_compound_additional_costs() {
        let payload = json!({
            "event": "cast.cost",
            "handler_id": "casting.lifecycle.fixed-public.v1",
            "lifecycle": {
                "ability_id": "ab1",
                "additional_costs": [
                    {"amount": 3, "kind": "fixed_life_payment", "schema_version": 1},
                    {"count": 1, "kind": "random_discard", "schema_version": 1}
                ],
                "cost_text": "Pay 3 life, Discard a card at random",
                "counter_count": null,
                "exile_count": null,
                "kind": "buyback",
                "line_index": 0,
                "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
                "oracle_line": "Buyback—Pay 3 life, Discard a card at random.",
                "schema_version": 5
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let spec = parse_nonmana_buyback_lifecycle(6, payload.as_object().unwrap()).unwrap();
        assert_eq!(spec.additional_costs.len(), 2);

        let mut bad = payload.clone();
        bad["lifecycle"]["counter_count"] = json!(1);
        assert!(parse_nonmana_buyback_lifecycle(6, bad.as_object().unwrap()).is_err());
    }

    #[test]
    fn library_top_action_filter_parses_multi_branch_and_lowers_simple_filtered() {
        let single_subtype = json!({
            "event": "action.permission",
            "handler_id": "permission.action.library-top-action.v1",
            "land_queries": [],
            "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": ["goblin"],
                "supertypes_all": [], "tapped": null, "token": null,
                "types_all": [], "types_any": [], "zones": []
            }]
        });
        let parsed = parse_library_top_action_filter_ext(6, single_subtype.as_object().unwrap()).unwrap();
        assert_eq!(
            parsed.try_lower_single_filtered(),
            Some(TopOfLibraryFilter::Filtered {
                types_all: vec![],
                types_any: vec![],
                subtypes_all: vec!["goblin".to_string()],
                subtypes_any: vec![],
                supertypes_all: vec![],
                keywords_all: vec![],
                keywords_any: vec![],
                allow_lands: false,
                exclude_lands: true,
                historic: false,
            })
        );

        let multi_branch = json!({
            "event": "action.permission",
            "handler_id": "permission.action.library-top-action.v1",
            "land_queries": [],
            "schema_version": 1,
            "spell_queries": [
                {
                    "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                    "excluded_types": ["land"], "include_phased_out": false, "keywords_all": ["flash"],
                    "known_to_actor": null, "owner": null, "subtypes_all": [],
                    "supertypes_all": [], "tapped": null, "token": null,
                    "types_all": [], "types_any": [], "zones": []
                },
                {
                    "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                    "excluded_types": ["land"], "include_phased_out": false, "keywords_all": ["flying"],
                    "known_to_actor": null, "owner": null, "subtypes_all": [],
                    "supertypes_all": [], "tapped": null, "token": null,
                    "types_all": [], "types_any": [], "zones": []
                }
            ]
        });
        let parsed_multi =
            parse_library_top_action_filter_ext(6, multi_branch.as_object().unwrap()).unwrap();
        assert_eq!(parsed_multi.spell_branches.len(), 2);
        assert!(parsed_multi.try_lower_single_filtered().is_none());
    }
}
