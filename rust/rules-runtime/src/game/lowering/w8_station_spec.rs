//! W8_HOOKLIST:
//! Additive Wave 8E zero-compile specification module for CR 721 Station cards
//! (Spacecraft & Planet permanents) mined from `np_project_v6_wave7_final/results.jsonl`
//! and `corpus_enriched_jsonl` (70 total cards; 66 commander-legal:
//! 32 `Artifact — Spacecraft`, 29 `Legendary Artifact — Spacecraft`, 5 `Land — Planet`).
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    pub mod w8_station_spec;
//!    ```
//!
//! 2. Activation cost admission in `rust/rules-runtime/src/game/lowering/costs.rs`
//!    and `rust/rules-runtime/src/game/lowering/activations.rs`:
//!    - Admit `costs.choices` entry with `k == "station"` (`ordinary-station-activation-v1`,
//!      handler `ability.activated.station.v1`, 70/70 cards) using
//!      `w8_station_spec::parse_station_cost(choice_val)`.
//!    - Replaces Wave 7 blocker: `selected activation cost kind "station" is not admitted` (70/70).
//!
//! 3. Activation instruction lowering in `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    - Admit `op == "station"` with `amount == "$station.power"`,
//!      `card == "$source.zone_object"`, `source == "$source"` (70/70 cards) using
//!      `w8_station_spec::parse_station_effect(node_val)`.
//!
//! 4. Static station-symbol envelope lowering in `rust/rules-runtime/src/game/lowering/continuous.rs`:
//!    - Handle `continuous.characteristics.station-symbols.v1` (schema v1, 70/70 cards,
//!      80 total symbol tiers: 60 single-tier + 10 dual-tier) WITHOUT requiring a
//!      `"condition"` key (symbols carry their own `minimum` charge-counter threshold).
//!    - Pair with `ability.static.component-scope.v1` (70/70 cards) via
//!      `w8_station_spec::parse_station_symbol_handler` and
//!      `w8_station_spec::parse_station_component_scope`.
//!    - Replaces Wave 7 blocker:
//!      `unsupported continuous handler envelope for continuous.characteristics.station-symbols.v1 v1 is missing required key "condition"` (70/70).
//!
//! 5. Continuous layer evaluation in `rust/rules-runtime/src/game/layers/facts.rs`:
//!    - Evaluate `StationRuntimeState::active_tiers(spec)` against the permanent's current
//!      `charge` counter count:
//!      * If any active tier has `power`/`toughness`, grant `CardType::Creature` (Layer 4)
//!        and set base power/toughness from the highest active creature tier (Layer 7b).
//!      * Grant `StationRuntimeState::active_keywords(spec)` (Layer 6) and unlock static /
//!        triggered / activated abilities whose `semantic_key` appears in an active tier.
//!
//! 6. Action legality & resolution in `rust/rules-runtime/src/game/actions/activate.rs`:
//!    - Enforce sorcery-only timing (`StationTimingContext`) and candidate rules
//!      (`StationTapCandidate`: another untapped creature you control on the battlefield).
//!    - Tap the chosen creature as cost; on resolution call
//!      `StationRuntimeState::apply_station(tapped_creature_power)` (CR 721.2a: power <= 0
//!      puts 0 charge counters).
//!
//! 7. Observed corpus breakdown (70 total / 66 commander-legal):
//!    - Permanent kinds: 65 Spacecraft (61 CL), 5 Planet (5 CL: Kavaron, Susur Secundi,
//!      Adagia, Evendo, Uthros).
//!    - Non-creature Spacecrafts (3 CL): The Eternity Elevator, Deep Space 9, Transwarp Hub.
//!    - Dual-tier Spacecrafts (10 CL): Lumen-Class Frigate (2/12), Inspirit, Flagship Vessel (1/8),
//!      D-7 Battle Cruiser (3/8), Exploration Broodship (3/8), Hearthhull, the Worldseed (2/8),
//!      Entropic Battlecruiser (1/8), Synthesizer Labship (2/9), Dawnsire, Sunstar Dreadnought (10/20),
//!      U.S.S. Prometheus, Prototype (4/8), Uthros Research Craft (3/12).
//!    - Thresholds observed (80 tiers): 1(2), 2(3), 3(6), 4(4), 5(3), 6(11), 7(9), 8(19),
//!      9(4), 10(7), 12(9), 16(1), 20(2).
//!    - Keywords observed (9 distinct): flying(59), vigilance(9), lifelink(4), haste(4),
//!      trample(2), deathtouch(2), first strike(1), hexproof(1), menace(1).
//!
//! Zero card-name dispatch, zero silent fallbacks, zero modifications to existing files.

use crate::game::artifacts::Keyword;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt;

/// Exact template id emitted for Station activation abilities (70/70 corpus cards).
pub const STATION_ACTIVATION_TEMPLATE_ID: &str = "ordinary-station-activation-v1";
/// Exact runtime handler id emitted for Station activations (70/70 corpus cards).
pub const STATION_ACTIVATION_HANDLER_ID: &str = "ability.activated.station.v1";
/// Exact template id emitted for Station symbol threshold scopes (70/70 corpus cards).
pub const STATION_SYMBOL_SCOPES_TEMPLATE_ID: &str = "station-symbol-scopes-v1";
/// Exact runtime handler id emitted for Station symbol definitions (70/70 corpus cards).
pub const STATION_SYMBOLS_HANDLER_ID: &str = "continuous.characteristics.station-symbols.v1";
/// Exact runtime handler id emitted for Station component scopes (70/70 corpus cards).
pub const STATION_COMPONENT_SCOPE_HANDLER_ID: &str = "ability.static.component-scope.v1";
/// Minimum lowering schema version required to admit CR 721 Station lowering.
pub const MIN_STATION_SCHEMA_VERSION: u16 = 6;

/// Counter kind placed by CR 721 Station activations.
pub const STATION_CHARGE_COUNTER_NAME: &str = "charge";
/// Exact dynamic amount sentinel referencing the tapped creature's power.
pub const STATION_POWER_AMOUNT_SENTINEL: &str = "$station.power";
/// Exact card destination sentinel for the Station permanent.
pub const STATION_SOURCE_CARD_SENTINEL: &str = "$source.zone_object";
/// Exact source sentinel for the Station permanent.
pub const STATION_SOURCE_REF_SENTINEL: &str = "$source";

/// Subtype classification for CR 721 Station permanents.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StationPermanentKind {
    Spacecraft,
    Planet,
}

impl StationPermanentKind {
    /// Parses the Station permanent kind strictly from a Scryfall/printed type line.
    pub fn from_type_line(type_line: &str) -> Option<Self> {
        let lower = type_line.to_ascii_lowercase();
        let has_spacecraft = lower.split_whitespace().any(|tok| tok == "spacecraft");
        let has_planet = lower.split_whitespace().any(|tok| tok == "planet");
        match (has_spacecraft, has_planet) {
            (true, false) => Some(Self::Spacecraft),
            (false, true) => Some(Self::Planet),
            _ => None,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Spacecraft => "spacecraft",
            Self::Planet => "planet",
        }
    }

    /// Planets are Lands and never gain printed creature P/T from a station symbol tier.
    pub const fn may_become_creature_from_station(self) -> bool {
        matches!(self, Self::Spacecraft)
    }
}

/// Strict error type for Station spec parsing, validation, and activation legality.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum StationError {
    MissingField {
        context: &'static str,
        field: &'static str,
    },
    InvalidField {
        context: &'static str,
        field: &'static str,
        detail: String,
    },
    UnsupportedKeyword(String),
    UnknownPermanentKind(String),
    NoStationTiers,
    InvalidThresholdOrder {
        previous: u32,
        current: u32,
    },
    IncompletePowerToughnessPair {
        minimum: u32,
    },
    PlanetCannotGrantCreatureStats {
        minimum: u32,
    },
    PrintedStatMismatch {
        minimum: u32,
        expected: (i32, i32),
        found: (i32, i32),
    },
    DuplicateSemanticKey {
        minimum: u32,
        semantic_key: String,
    },
    UnknownScopeChildKey {
        parent_semantic_key: String,
        child_semantic_key: String,
    },
    TimingNotSorcery(&'static str),
    InvalidTapCandidate(&'static str),
    SchemaVersionTooLow {
        required: u16,
        actual: u16,
    },
}

impl fmt::Display for StationError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::MissingField { context, field } => {
                write!(out, "station {context} is missing required field `{field}`")
            }
            Self::InvalidField {
                context,
                field,
                detail,
            } => write!(out, "station {context} has invalid field `{field}`: {detail}"),
            Self::UnsupportedKeyword(kw) => write!(out, "unsupported station keyword `{kw}`"),
            Self::UnknownPermanentKind(tl) => {
                write!(out, "type line `{tl}` is neither Spacecraft nor Planet")
            }
            Self::NoStationTiers => write!(out, "station spec must declare at least one tier"),
            Self::InvalidThresholdOrder { previous, current } => write!(
                out,
                "station thresholds must be strictly increasing: {previous} followed by {current}"
            ),
            Self::IncompletePowerToughnessPair { minimum } => write!(
                out,
                "station tier {minimum}+ must specify both power and toughness or neither"
            ),
            Self::PlanetCannotGrantCreatureStats { minimum } => write!(
                out,
                "Planet station tier {minimum}+ cannot grant creature power/toughness"
            ),
            Self::PrintedStatMismatch {
                minimum,
                expected,
                found,
            } => write!(
                out,
                "station tier {minimum}+ P/T {found:?} does not match printed P/T {expected:?}"
            ),
            Self::DuplicateSemanticKey {
                minimum,
                semantic_key,
            } => write!(
                out,
                "station tier {minimum}+ repeats semantic key `{semantic_key}`"
            ),
            Self::UnknownScopeChildKey {
                parent_semantic_key,
                child_semantic_key,
            } => write!(
                out,
                "station component scope `{parent_semantic_key}` references unknown child key `{child_semantic_key}`"
            ),
            Self::TimingNotSorcery(reason) => {
                write!(out, "cannot activate Station right now: {reason}")
            }
            Self::InvalidTapCandidate(reason) => {
                write!(out, "invalid creature to tap for Station: {reason}")
            }
            Self::SchemaVersionTooLow { required, actual } => write!(
                out,
                "station lowering requires schema-v{required} (got v{actual})"
            ),
        }
    }
}

impl std::error::Error for StationError {}

/// Parsed CR 721 Station activation cost (`ordinary-station-activation-v1`).
///
/// Matches the canonical corpus shape:
/// `{"k": "station", "n": 1, "other": 1, "t": "creature", "z": "battlefield"}`
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationCostSpec {
    pub count: u32,
    pub other_only: bool,
    pub required_type: String,
    pub zone: String,
}

impl StationCostSpec {
    pub fn canonical() -> Self {
        Self {
            count: 1,
            other_only: true,
            required_type: "creature".to_string(),
            zone: "battlefield".to_string(),
        }
    }
}

/// Parsed CR 721 Station effect node (`op == "station"`).
///
/// Matches the canonical corpus shape:
/// `{"amount": "$station.power", "card": "$source.zone_object", "op": "station", "source": "$source"}`
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationEffectSpec {
    pub op: String,
    pub amount: String,
    pub card: String,
    pub source: String,
    pub counter_name: String,
}

impl StationEffectSpec {
    pub fn canonical() -> Self {
        Self {
            op: "station".to_string(),
            amount: STATION_POWER_AMOUNT_SENTINEL.to_string(),
            card: STATION_SOURCE_CARD_SENTINEL.to_string(),
            source: STATION_SOURCE_REF_SENTINEL.to_string(),
            counter_name: STATION_CHARGE_COUNTER_NAME.to_string(),
        }
    }
}

/// A single station symbol threshold tier (e.g. `9+ | Flying, first strike` with `3/4`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationTierSpec {
    pub minimum: u32,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: Vec<Keyword>,
    pub semantic_keys: Vec<String>,
}

impl StationTierSpec {
    /// True when reaching this tier turns the Spacecraft into an artifact creature with P/T.
    pub const fn grants_creature(&self) -> bool {
        self.power.is_some() && self.toughness.is_some()
    }

    /// True when `charge_counters` meets or exceeds this tier's threshold.
    pub const fn is_active_at(&self, charge_counters: u32) -> bool {
        charge_counters >= self.minimum
    }

    /// Returns `(power, toughness)` when this tier defines creature stats.
    pub const fn creature_stats(&self) -> Option<(i32, i32)> {
        match (self.power, self.toughness) {
            (Some(p), Some(t)) => Some((p, t)),
            _ => None,
        }
    }
}

/// Parsed `ability.static.component-scope.v1` envelope attached to station symbol tiers.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationComponentScope {
    pub parent_semantic_key: String,
    pub child_semantic_keys: Vec<String>,
    pub keywords: Vec<Keyword>,
}

/// Complete lowered specification for a CR 721 Station permanent (Spacecraft or Planet).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationSpec {
    pub permanent_kind: StationPermanentKind,
    pub is_legendary: bool,
    pub printed_power: Option<i32>,
    pub printed_toughness: Option<i32>,
    pub activation_ability_id: String,
    pub activation_cost: StationCostSpec,
    pub activation_effect: StationEffectSpec,
    pub tiers: Vec<StationTierSpec>,
    pub component_scopes: Vec<StationComponentScope>,
}

impl StationSpec {
    /// Lowest charge-counter threshold on this permanent.
    pub fn min_threshold(&self) -> Option<u32> {
        self.tiers.first().map(|t| t.minimum)
    }

    /// Highest charge-counter threshold on this permanent.
    pub fn max_threshold(&self) -> Option<u32> {
        self.tiers.last().map(|t| t.minimum)
    }

    /// Threshold at which this permanent first becomes a creature, if any.
    pub fn creature_threshold(&self) -> Option<u32> {
        self.tiers
            .iter()
            .find(|t| t.grants_creature())
            .map(|t| t.minimum)
    }
}

/// Timing context required to check sorcery-only Station activation legality (CR 721.2).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct StationTimingContext {
    pub is_active_players_main_phase: bool,
    pub stack_is_empty: bool,
    pub source_on_battlefield: bool,
}

/// Candidate creature proposed to be tapped to pay a Station activation cost.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct StationTapCandidate {
    pub is_same_as_source: bool,
    pub controlled_by_activator: bool,
    pub on_battlefield: bool,
    pub is_creature: bool,
    pub is_tapped: bool,
    pub power: i32,
}

/// Mutable battlefield runtime state for a Station permanent.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationRuntimeState {
    pub charge_counters: u32,
    pub station_activations: u32,
}

impl StationRuntimeState {
    pub const fn new() -> Self {
        Self {
            charge_counters: 0,
            station_activations: 0,
        }
    }

    pub const fn with_charge_counters(charge_counters: u32) -> Self {
        Self {
            charge_counters,
            station_activations: 0,
        }
    }

    /// Validates whether a player may activate Station right now with `candidate`.
    pub fn can_activate_station(
        &self,
        spec: &StationSpec,
        timing: StationTimingContext,
        candidate: StationTapCandidate,
    ) -> Result<(), StationError> {
        if !timing.source_on_battlefield {
            return Err(StationError::TimingNotSorcery(
                "source permanent is not on the battlefield",
            ));
        }
        if !timing.is_active_players_main_phase {
            return Err(StationError::TimingNotSorcery(
                "Station may only be activated during your main phase",
            ));
        }
        if !timing.stack_is_empty {
            return Err(StationError::TimingNotSorcery(
                "Station may only be activated when the stack is empty",
            ));
        }
        if spec.activation_cost.other_only && candidate.is_same_as_source {
            return Err(StationError::InvalidTapCandidate(
                "must tap another creature, not the Station permanent itself",
            ));
        }
        if !candidate.controlled_by_activator {
            return Err(StationError::InvalidTapCandidate(
                "creature must be controlled by the activating player",
            ));
        }
        if !candidate.on_battlefield {
            return Err(StationError::InvalidTapCandidate(
                "creature must be on the battlefield",
            ));
        }
        if !candidate.is_creature {
            return Err(StationError::InvalidTapCandidate(
                "tapped permanent must be a creature",
            ));
        }
        if candidate.is_tapped {
            return Err(StationError::InvalidTapCandidate(
                "creature is already tapped",
            ));
        }
        Ok(())
    }

    /// Resolves a Station activation after tapping a creature with `tapped_creature_power`.
    /// Per CR 721.2a, power <= 0 places 0 charge counters (still counts as an activation).
    pub fn apply_station(&mut self, tapped_creature_power: i32) -> u32 {
        let delta = if tapped_creature_power > 0 {
            tapped_creature_power as u32
        } else {
            0
        };
        self.charge_counters = self.charge_counters.saturating_add(delta);
        self.station_activations = self.station_activations.saturating_add(1);
        delta
    }

    /// Removes up to `count` charge counters (saturating at 0), returning how many were removed.
    pub fn remove_charge_counters(&mut self, count: u32) -> u32 {
        let removed = self.charge_counters.min(count);
        self.charge_counters -= removed;
        removed
    }

    /// Resets runtime state when the permanent leaves the battlefield (CR 400.7).
    pub fn clear_on_zone_change(&mut self) {
        self.charge_counters = 0;
        self.station_activations = 0;
    }

    /// Returns all tiers currently active at `self.charge_counters` in ascending threshold order.
    pub fn active_tiers<'a>(&self, spec: &'a StationSpec) -> Vec<&'a StationTierSpec> {
        spec.tiers
            .iter()
            .filter(|tier| tier.is_active_at(self.charge_counters))
            .collect()
    }

    /// Returns `(power, toughness)` from the highest active creature tier, if any.
    pub fn active_creature_pt(&self, spec: &StationSpec) -> Option<(i32, i32)> {
        if !spec.permanent_kind.may_become_creature_from_station() {
            return None;
        }
        spec.tiers
            .iter()
            .rev()
            .find(|tier| tier.is_active_at(self.charge_counters) && tier.grants_creature())
            .and_then(StationTierSpec::creature_stats)
    }

    /// True when the permanent is currently a creature via an active station symbol tier.
    pub fn is_creature(&self, spec: &StationSpec) -> bool {
        self.active_creature_pt(spec).is_some()
    }

    /// Deduplicated set of keywords granted by all currently active tiers.
    pub fn active_keywords(&self, spec: &StationSpec) -> BTreeSet<Keyword> {
        let mut out = BTreeSet::new();
        for tier in self.active_tiers(spec) {
            for kw in &tier.keywords {
                out.insert(*kw);
            }
        }
        out
    }

    /// True when `semantic_key` belongs to any currently active station tier.
    pub fn is_semantic_key_unlocked(&self, spec: &StationSpec, semantic_key: &str) -> bool {
        self.active_tiers(spec)
            .into_iter()
            .any(|tier| tier.semantic_keys.iter().any(|k| k == semantic_key))
    }

    /// Map of every semantic key declared in `spec` to whether it is currently unlocked.
    pub fn semantic_key_states(&self, spec: &StationSpec) -> BTreeMap<String, bool> {
        let mut out = BTreeMap::new();
        for tier in &spec.tiers {
            let active = tier.is_active_at(self.charge_counters);
            for key in &tier.semantic_keys {
                out.insert(key.clone(), active);
            }
        }
        out
    }
}

/// Enforce schema-v6 gating before admitting CR 721 Station lowering.
pub const fn require_station_schema_v6(schema_version: u16) -> Result<(), StationError> {
    if schema_version < MIN_STATION_SCHEMA_VERSION {
        return Err(StationError::SchemaVersionTooLow {
            required: MIN_STATION_SCHEMA_VERSION,
            actual: schema_version,
        });
    }
    Ok(())
}

/// Parses one of the 9 station-tier keywords strictly into `crate::game::artifacts::Keyword`.
pub fn parse_station_keyword(raw: &str) -> Result<Keyword, StationError> {
    match raw.trim().to_ascii_lowercase().as_str() {
        "flying" => Ok(Keyword::Flying),
        "first strike" => Ok(Keyword::FirstStrike),
        "deathtouch" => Ok(Keyword::Deathtouch),
        "haste" => Ok(Keyword::Haste),
        "hexproof" => Ok(Keyword::Hexproof),
        "lifelink" => Ok(Keyword::Lifelink),
        "menace" => Ok(Keyword::Menace),
        "trample" => Ok(Keyword::Trample),
        "vigilance" => Ok(Keyword::Vigilance),
        other => Err(StationError::UnsupportedKeyword(other.to_string())),
    }
}

fn req_obj<'a>(value: &'a Value, context: &'static str) -> Result<&'a serde_json::Map<String, Value>, StationError> {
    value.as_object().ok_or_else(|| StationError::InvalidField {
        context,
        field: "<root>",
        detail: "expected JSON object".to_string(),
    })
}

fn req_str<'a>(
    map: &'a serde_json::Map<String, Value>,
    context: &'static str,
    field: &'static str,
) -> Result<&'a str, StationError> {
    map.get(field)
        .and_then(Value::as_str)
        .ok_or(StationError::MissingField { context, field })
}

fn req_u32(
    map: &serde_json::Map<String, Value>,
    context: &'static str,
    field: &'static str,
) -> Result<u32, StationError> {
    let raw = map
        .get(field)
        .ok_or(StationError::MissingField { context, field })?;
    let n = raw.as_u64().ok_or_else(|| StationError::InvalidField {
        context,
        field,
        detail: format!("expected non-negative integer, got {raw}"),
    })?;
    u32::try_from(n).map_err(|_| StationError::InvalidField {
        context,
        field,
        detail: format!("u32 overflow: {n}"),
    })
}

fn opt_i32(
    map: &serde_json::Map<String, Value>,
    context: &'static str,
    field: &'static str,
) -> Result<Option<i32>, StationError> {
    match map.get(field) {
        None | Some(Value::Null) => Ok(None),
        Some(v) => {
            if let Some(n) = v.as_i64() {
                i32::try_from(n).map(Some).map_err(|_| StationError::InvalidField {
                    context,
                    field,
                    detail: format!("i32 overflow: {n}"),
                })
            } else if let Some(s) = v.as_str() {
                s.trim()
                    .parse::<i32>()
                    .map(Some)
                    .map_err(|_| StationError::InvalidField {
                        context,
                        field,
                        detail: format!("expected integer string, got `{s}`"),
                    })
            } else {
                Err(StationError::InvalidField {
                    context,
                    field,
                    detail: format!("expected integer or null, got {v}"),
                })
            }
        }
    }
}

/// Strictly parses a `costs.choices` object for `k == "station"`.
pub fn parse_station_cost(value: &Value) -> Result<StationCostSpec, StationError> {
    const CTX: &str = "activation_cost";
    let map = req_obj(value, CTX)?;
    let kind = req_str(map, CTX, "k")?;
    if kind != "station" {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "k",
            detail: format!("expected `station`, got `{kind}`"),
        });
    }
    let count = req_u32(map, CTX, "n")?;
    if count == 0 {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "n",
            detail: "must be >= 1".to_string(),
        });
    }
    let other_flag = req_u32(map, CTX, "other")?;
    let other_only = match other_flag {
        1 => true,
        v => {
            return Err(StationError::InvalidField {
                context: CTX,
                field: "other",
                detail: format!("CR 721 requires tapping another creature (other=1), got {v}"),
            });
        }
    };
    let required_type = req_str(map, CTX, "t")?.to_string();
    if required_type != "creature" {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "t",
            detail: format!("expected `creature`, got `{required_type}`"),
        });
    }
    let zone = req_str(map, CTX, "z")?.to_string();
    if zone != "battlefield" {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "z",
            detail: format!("expected `battlefield`, got `{zone}`"),
        });
    }
    Ok(StationCostSpec {
        count,
        other_only,
        required_type,
        zone,
    })
}

/// Strictly parses a Station `effect_nodes` object (`op == "station"`).
pub fn parse_station_effect(value: &Value) -> Result<StationEffectSpec, StationError> {
    const CTX: &str = "activation_effect";
    let map = req_obj(value, CTX)?;
    let op = req_str(map, CTX, "op")?.to_string();
    if op != "station" {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "op",
            detail: format!("expected `station`, got `{op}`"),
        });
    }
    let amount = req_str(map, CTX, "amount")?.to_string();
    if amount != STATION_POWER_AMOUNT_SENTINEL {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "amount",
            detail: format!("expected `{STATION_POWER_AMOUNT_SENTINEL}`, got `{amount}`"),
        });
    }
    let card = req_str(map, CTX, "card")?.to_string();
    if card != STATION_SOURCE_CARD_SENTINEL {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "card",
            detail: format!("expected `{STATION_SOURCE_CARD_SENTINEL}`, got `{card}`"),
        });
    }
    let source = req_str(map, CTX, "source")?.to_string();
    if source != STATION_SOURCE_REF_SENTINEL {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "source",
            detail: format!("expected `{STATION_SOURCE_REF_SENTINEL}`, got `{source}`"),
        });
    }
    Ok(StationEffectSpec {
        op,
        amount,
        card,
        source,
        counter_name: STATION_CHARGE_COUNTER_NAME.to_string(),
    })
}

/// Strictly parses a single symbol tier from `continuous.characteristics.station-symbols.v1`.
pub fn parse_station_tier(value: &Value) -> Result<StationTierSpec, StationError> {
    const CTX: &str = "symbol_tier";
    let map = req_obj(value, CTX)?;
    let minimum = req_u32(map, CTX, "minimum")?;
    let power = opt_i32(map, CTX, "power")?;
    let toughness = opt_i32(map, CTX, "toughness")?;

    let kw_arr = map
        .get("keywords")
        .and_then(Value::as_array)
        .ok_or(StationError::MissingField {
            context: CTX,
            field: "keywords",
        })?;
    let mut keywords = Vec::with_capacity(kw_arr.len());
    for kw_val in kw_arr {
        let kw_str = kw_val.as_str().ok_or_else(|| StationError::InvalidField {
            context: CTX,
            field: "keywords",
            detail: format!("expected string keyword, got {kw_val}"),
        })?;
        keywords.push(parse_station_keyword(kw_str)?);
    }

    let sk_arr = map
        .get("semantic_keys")
        .and_then(Value::as_array)
        .ok_or(StationError::MissingField {
            context: CTX,
            field: "semantic_keys",
        })?;
    let mut semantic_keys = Vec::with_capacity(sk_arr.len());
    for sk_val in sk_arr {
        let sk_str = sk_val.as_str().ok_or_else(|| StationError::InvalidField {
            context: CTX,
            field: "semantic_keys",
            detail: format!("expected string semantic_key, got {sk_val}"),
        })?;
        semantic_keys.push(sk_str.to_string());
    }

    Ok(StationTierSpec {
        minimum,
        power,
        toughness,
        keywords,
        semantic_keys,
    })
}

/// Parses a `continuous.characteristics.station-symbols.v1` handler object (no `"condition"` key required).
pub fn parse_station_symbol_handler(value: &Value) -> Result<Vec<StationTierSpec>, StationError> {
    const CTX: &str = "symbol_handler";
    let map = req_obj(value, CTX)?;
    let handler_id = req_str(map, CTX, "handler_id")?;
    if handler_id != STATION_SYMBOLS_HANDLER_ID {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "handler_id",
            detail: format!("expected `{STATION_SYMBOLS_HANDLER_ID}`, got `{handler_id}`"),
        });
    }
    let schema_version = req_u32(map, CTX, "schema_version")?;
    if schema_version != 1 {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "schema_version",
            detail: format!("expected schema_version 1, got {schema_version}"),
        });
    }
    let event = req_str(map, CTX, "event")?;
    if event != "characteristics.evaluate" {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "event",
            detail: format!("expected `characteristics.evaluate`, got `{event}`"),
        });
    }
    let symbols = map
        .get("symbols")
        .and_then(Value::as_array)
        .ok_or(StationError::MissingField {
            context: CTX,
            field: "symbols",
        })?;
    if symbols.is_empty() {
        return Err(StationError::NoStationTiers);
    }
    symbols.iter().map(parse_station_tier).collect()
}

/// Parses an `ability.static.component-scope.v1` handler object for Station symbols.
pub fn parse_station_component_scope(value: &Value) -> Result<StationComponentScope, StationError> {
    const CTX: &str = "component_scope";
    let map = req_obj(value, CTX)?;
    let handler_id = req_str(map, CTX, "handler_id")?;
    if handler_id != STATION_COMPONENT_SCOPE_HANDLER_ID {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "handler_id",
            detail: format!("expected `{STATION_COMPONENT_SCOPE_HANDLER_ID}`, got `{handler_id}`"),
        });
    }
    let schema_version = req_u32(map, CTX, "schema_version")?;
    if schema_version != 1 {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "schema_version",
            detail: format!("expected schema_version 1, got {schema_version}"),
        });
    }
    let event = req_str(map, CTX, "event")?;
    if event != "characteristics.evaluate" {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "event",
            detail: format!("expected `characteristics.evaluate`, got `{event}`"),
        });
    }
    let fragment = map
        .get("fragment")
        .and_then(Value::as_object)
        .ok_or(StationError::MissingField {
            context: CTX,
            field: "fragment",
        })?;
    let fragment_kind = req_str(fragment, CTX, "kind")?;
    if fragment_kind != "static_component_scope" {
        return Err(StationError::InvalidField {
            context: CTX,
            field: "fragment.kind",
            detail: format!("expected `static_component_scope`, got `{fragment_kind}`"),
        });
    }
    let val = fragment
        .get("value")
        .and_then(Value::as_object)
        .ok_or(StationError::MissingField {
            context: CTX,
            field: "fragment.value",
        })?;
    let parent_semantic_key = req_str(val, CTX, "parent_semantic_key")?.to_string();
    let child_arr = val
        .get("child_semantic_keys")
        .and_then(Value::as_array)
        .ok_or(StationError::MissingField {
            context: CTX,
            field: "child_semantic_keys",
        })?;
    let mut child_semantic_keys = Vec::with_capacity(child_arr.len());
    for c in child_arr {
        let s = c.as_str().ok_or_else(|| StationError::InvalidField {
            context: CTX,
            field: "child_semantic_keys",
            detail: format!("expected string, got {c}"),
        })?;
        child_semantic_keys.push(s.to_string());
    }
    let kw_arr = val
        .get("keywords")
        .and_then(Value::as_array)
        .ok_or(StationError::MissingField {
            context: CTX,
            field: "keywords",
        })?;
    let mut keywords = Vec::with_capacity(kw_arr.len());
    for kw_val in kw_arr {
        let kw_str = kw_val.as_str().ok_or_else(|| StationError::InvalidField {
            context: CTX,
            field: "keywords",
            detail: format!("expected string keyword, got {kw_val}"),
        })?;
        keywords.push(parse_station_keyword(kw_str)?);
    }
    Ok(StationComponentScope {
        parent_semantic_key,
        child_semantic_keys,
        keywords,
    })
}

/// Extracts and validates a complete `StationSpec` directly from an enriched corpus card JSON object.
pub fn parse_station_spec_from_json(card_json: &Value) -> Result<StationSpec, StationError> {
    const CTX: &str = "card";
    let root = req_obj(card_json, CTX)?;
    let printed = root
        .get("printed")
        .and_then(Value::as_object)
        .ok_or(StationError::MissingField {
            context: CTX,
            field: "printed",
        })?;
    let type_line = req_str(printed, "printed", "type_line")?;
    let permanent_kind = StationPermanentKind::from_type_line(type_line)
        .ok_or_else(|| StationError::UnknownPermanentKind(type_line.to_string()))?;
    let is_legendary = type_line
        .to_ascii_lowercase()
        .split_whitespace()
        .any(|tok| tok == "legendary");
    let printed_power = opt_i32(printed, "printed", "power")?;
    let printed_toughness = opt_i32(printed, "printed", "toughness")?;

    let program = root
        .get("program")
        .and_then(Value::as_object)
        .ok_or(StationError::MissingField {
            context: CTX,
            field: "program",
        })?;
    let abilities = program
        .get("abilities")
        .and_then(Value::as_array)
        .ok_or(StationError::MissingField {
            context: "program",
            field: "abilities",
        })?;

    let mut activation_ability_id: Option<String> = None;
    let mut activation_cost: Option<StationCostSpec> = None;
    let mut activation_effect: Option<StationEffectSpec> = None;
    let mut tiers: Vec<StationTierSpec> = Vec::new();
    let mut component_scopes: Vec<StationComponentScope> = Vec::new();

    for ab in abilities {
        let Some(ab_map) = ab.as_object() else {
            continue;
        };
        let template_id = ab_map
            .get("runtime")
            .and_then(|r| r.get("provenance"))
            .and_then(|p| p.get("template_id"))
            .and_then(Value::as_str);

        if template_id == Some(STATION_ACTIVATION_TEMPLATE_ID) {
            activation_ability_id = ab_map
                .get("ability_id")
                .and_then(Value::as_str)
                .map(str::to_string);
            if let Some(choice) = ab_map
                .get("costs")
                .and_then(|c| c.get("choices"))
                .and_then(Value::as_array)
                .and_then(|arr| arr.first())
            {
                activation_cost = Some(parse_station_cost(choice)?);
            }
            if let Some(node) = ab_map
                .get("effect_nodes")
                .and_then(Value::as_array)
                .and_then(|arr| arr.first())
            {
                activation_effect = Some(parse_station_effect(node)?);
            }
        }

        if let Some(handlers) = ab_map
            .get("runtime")
            .and_then(|r| r.get("handlers"))
            .and_then(Value::as_array)
        {
            for handler in handlers {
                match handler.get("handler_id").and_then(Value::as_str) {
                    Some(STATION_SYMBOLS_HANDLER_ID) => {
                        tiers.extend(parse_station_symbol_handler(handler)?);
                    }
                    Some(STATION_COMPONENT_SCOPE_HANDLER_ID) => {
                        component_scopes.push(parse_station_component_scope(handler)?);
                    }
                    _ => {}
                }
            }
        }
    }

    let spec = StationSpec {
        permanent_kind,
        is_legendary,
        printed_power,
        printed_toughness,
        activation_ability_id: activation_ability_id.ok_or(StationError::MissingField {
            context: CTX,
            field: "ordinary-station-activation-v1",
        })?,
        activation_cost: activation_cost.ok_or(StationError::MissingField {
            context: CTX,
            field: "costs.choices[station]",
        })?,
        activation_effect: activation_effect.ok_or(StationError::MissingField {
            context: CTX,
            field: "effect_nodes[station]",
        })?,
        tiers,
        component_scopes,
    };

    validate_station_spec(&spec)?;
    Ok(spec)
}

/// Validates all CR 721 invariants on a `StationSpec`.
pub fn validate_station_spec(spec: &StationSpec) -> Result<(), StationError> {
    if spec.activation_cost.count == 0 {
        return Err(StationError::InvalidField {
            context: "activation_cost",
            field: "n",
            detail: "must be >= 1".to_string(),
        });
    }
    if !spec.activation_cost.other_only {
        return Err(StationError::InvalidField {
            context: "activation_cost",
            field: "other",
            detail: "CR 721 requires tapping another creature (other=1)".to_string(),
        });
    }
    if spec.activation_cost.required_type != "creature" {
        return Err(StationError::InvalidField {
            context: "activation_cost",
            field: "t",
            detail: format!("expected `creature`, got `{}`", spec.activation_cost.required_type),
        });
    }
    if spec.activation_cost.zone != "battlefield" {
        return Err(StationError::InvalidField {
            context: "activation_cost",
            field: "z",
            detail: format!("expected `battlefield`, got `{}`", spec.activation_cost.zone),
        });
    }

    if spec.activation_effect.op != "station" {
        return Err(StationError::InvalidField {
            context: "activation_effect",
            field: "op",
            detail: format!("expected `station`, got `{}`", spec.activation_effect.op),
        });
    }
    if spec.activation_effect.amount != STATION_POWER_AMOUNT_SENTINEL {
        return Err(StationError::InvalidField {
            context: "activation_effect",
            field: "amount",
            detail: format!(
                "expected `{STATION_POWER_AMOUNT_SENTINEL}`, got `{}`",
                spec.activation_effect.amount
            ),
        });
    }
    if spec.activation_effect.card != STATION_SOURCE_CARD_SENTINEL {
        return Err(StationError::InvalidField {
            context: "activation_effect",
            field: "card",
            detail: format!(
                "expected `{STATION_SOURCE_CARD_SENTINEL}`, got `{}`",
                spec.activation_effect.card
            ),
        });
    }
    if spec.activation_effect.source != STATION_SOURCE_REF_SENTINEL {
        return Err(StationError::InvalidField {
            context: "activation_effect",
            field: "source",
            detail: format!(
                "expected `{STATION_SOURCE_REF_SENTINEL}`, got `{}`",
                spec.activation_effect.source
            ),
        });
    }
    if spec.activation_effect.counter_name != STATION_CHARGE_COUNTER_NAME {
        return Err(StationError::InvalidField {
            context: "activation_effect",
            field: "counter_name",
            detail: format!(
                "expected `{STATION_CHARGE_COUNTER_NAME}`, got `{}`",
                spec.activation_effect.counter_name
            ),
        });
    }

    if spec.tiers.is_empty() {
        return Err(StationError::NoStationTiers);
    }

    let mut prev_min: Option<u32> = None;
    let mut known_keys: BTreeSet<&str> = BTreeSet::new();

    for tier in &spec.tiers {
        if tier.minimum == 0 {
            return Err(StationError::InvalidField {
                context: "symbol_tier",
                field: "minimum",
                detail: "threshold must be >= 1".to_string(),
            });
        }
        if let Some(prev) = prev_min {
            if tier.minimum <= prev {
                return Err(StationError::InvalidThresholdOrder {
                    previous: prev,
                    current: tier.minimum,
                });
            }
        }
        prev_min = Some(tier.minimum);

        match (tier.power, tier.toughness) {
            (Some(_), None) | (None, Some(_)) => {
                return Err(StationError::IncompletePowerToughnessPair {
                    minimum: tier.minimum,
                });
            }
            (Some(p), Some(t)) => {
                if !spec.permanent_kind.may_become_creature_from_station() {
                    return Err(StationError::PlanetCannotGrantCreatureStats {
                        minimum: tier.minimum,
                    });
                }
                if let (Some(pp), Some(pt)) = (spec.printed_power, spec.printed_toughness) {
                    if (p, t) != (pp, pt) {
                        return Err(StationError::PrintedStatMismatch {
                            minimum: tier.minimum,
                            expected: (pp, pt),
                            found: (p, t),
                        });
                    }
                }
            }
            (None, None) => {}
        }

        let mut tier_keys: BTreeSet<&str> = BTreeSet::new();
        for key in &tier.semantic_keys {
            if key.trim().is_empty() {
                return Err(StationError::InvalidField {
                    context: "symbol_tier",
                    field: "semantic_keys",
                    detail: "semantic_key must be non-empty".to_string(),
                });
            }
            if !tier_keys.insert(key.as_str()) {
                return Err(StationError::DuplicateSemanticKey {
                    minimum: tier.minimum,
                    semantic_key: key.clone(),
                });
            }
            known_keys.insert(key.as_str());
        }
    }

    for scope in &spec.component_scopes {
        for child_key in &scope.child_semantic_keys {
            if !known_keys.contains(child_key.as_str()) {
                return Err(StationError::UnknownScopeChildKey {
                    parent_semantic_key: scope.parent_semantic_key.clone(),
                    child_semantic_key: child_key.clone(),
                });
            }
        }
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sorcery_timing() -> StationTimingContext {
        StationTimingContext {
            is_active_players_main_phase: true,
            stack_is_empty: true,
            source_on_battlefield: true,
        }
    }

    fn valid_candidate(power: i32) -> StationTapCandidate {
        StationTapCandidate {
            is_same_as_source: false,
            controlled_by_activator: true,
            on_battlefield: true,
            is_creature: true,
            is_tapped: false,
            power,
        }
    }

    #[test]
    fn wedgelight_rammer_parses_and_activates_at_nine() {
        let card = json!({
            "printed": {
                "type_line": "Artifact — Spacecraft",
                "power": "3",
                "toughness": "4"
            },
            "program": {
                "abilities": [
                    {
                        "ability_id": "ability:ab2",
                        "costs": {
                            "choices": [
                                { "k": "station", "n": 1, "other": 1, "t": "creature", "z": "battlefield" }
                            ]
                        },
                        "effect_nodes": [
                            {
                                "amount": "$station.power",
                                "card": "$source.zone_object",
                                "op": "station",
                                "source": "$source"
                            }
                        ],
                        "runtime": {
                            "provenance": { "template_id": "ordinary-station-activation-v1" },
                            "handlers": []
                        }
                    },
                    {
                        "ability_id": "static:front:n3:station-symbol-scope",
                        "runtime": {
                            "provenance": { "template_id": "station-symbol-scopes-v1" },
                            "handlers": [
                                {
                                    "event": "characteristics.evaluate",
                                    "handler_id": "continuous.characteristics.station-symbols.v1",
                                    "schema_version": 1,
                                    "symbols": [
                                        {
                                            "keywords": ["first strike", "flying"],
                                            "minimum": 9,
                                            "power": 3,
                                            "semantic_keys": ["03259ab0:static:front:n3"],
                                            "toughness": 4
                                        }
                                    ]
                                },
                                {
                                    "event": "characteristics.evaluate",
                                    "handler_id": "ability.static.component-scope.v1",
                                    "schema_version": 1,
                                    "fragment": {
                                        "kind": "static_component_scope",
                                        "value": {
                                            "child_semantic_keys": ["03259ab0:static:front:n3"],
                                            "keywords": ["first strike", "flying"],
                                            "parent_semantic_key": "03259ab0:static:front:n3:station-symbol-scope",
                                            "schema_version": 1
                                        }
                                    }
                                }
                            ]
                        }
                    }
                ]
            }
        });

        let spec = parse_station_spec_from_json(&card).expect("valid Wedgelight Rammer spec");
        assert_eq!(spec.permanent_kind, StationPermanentKind::Spacecraft);
        assert_eq!(spec.creature_threshold(), Some(9));

        let mut state = StationRuntimeState::new();
        assert!(!state.is_creature(&spec));
        assert!(state.active_keywords(&spec).is_empty());

        state.can_activate_station(&spec, sorcery_timing(), valid_candidate(4)).unwrap();
        assert_eq!(state.apply_station(4), 4);
        assert!(!state.is_creature(&spec));

        assert_eq!(state.apply_station(5), 5);
        assert_eq!(state.charge_counters, 9);
        assert!(state.is_creature(&spec));
        assert_eq!(state.active_creature_pt(&spec), Some((3, 4)));
        assert!(state.active_keywords(&spec).contains(&Keyword::Flying));
        assert!(state.active_keywords(&spec).contains(&Keyword::FirstStrike));
        assert!(state.is_semantic_key_unlocked(&spec, "03259ab0:static:front:n3"));
    }

    #[test]
    fn rescue_skiff_rejects_illegal_timing_and_candidates() {
        let spec = StationSpec {
            permanent_kind: StationPermanentKind::Spacecraft,
            is_legendary: false,
            printed_power: Some(5),
            printed_toughness: Some(6),
            activation_ability_id: "ability:ab2".to_string(),
            activation_cost: StationCostSpec::canonical(),
            activation_effect: StationEffectSpec::canonical(),
            tiers: vec![StationTierSpec {
                minimum: 10,
                power: Some(5),
                toughness: Some(6),
                keywords: vec![Keyword::Flying],
                semantic_keys: vec!["112aaaf0:static:front:n3".to_string()],
            }],
            component_scopes: vec![],
        };
        validate_station_spec(&spec).unwrap();

        let state = StationRuntimeState::new();
        assert!(matches!(
            state.can_activate_station(
                &spec,
                StationTimingContext {
                    stack_is_empty: false,
                    ..sorcery_timing()
                },
                valid_candidate(3)
            ),
            Err(StationError::TimingNotSorcery(_))
        ));
        assert!(matches!(
            state.can_activate_station(
                &spec,
                sorcery_timing(),
                StationTapCandidate {
                    is_same_as_source: true,
                    ..valid_candidate(5)
                }
            ),
            Err(StationError::InvalidTapCandidate(_))
        ));
        assert!(matches!(
            state.can_activate_station(
                &spec,
                sorcery_timing(),
                StationTapCandidate {
                    is_tapped: true,
                    ..valid_candidate(5)
                }
            ),
            Err(StationError::InvalidTapCandidate(_))
        ));
    }

    #[test]
    fn eternity_elevator_never_becomes_creature_but_unlocks_tier() {
        let spec = StationSpec {
            permanent_kind: StationPermanentKind::Spacecraft,
            is_legendary: true,
            printed_power: None,
            printed_toughness: None,
            activation_ability_id: "ability:ab2".to_string(),
            activation_cost: StationCostSpec::canonical(),
            activation_effect: StationEffectSpec::canonical(),
            tiers: vec![StationTierSpec {
                minimum: 20,
                power: None,
                toughness: None,
                keywords: vec![],
                semantic_keys: vec!["11323af4:ability:ab3".to_string()],
            }],
            component_scopes: vec![],
        };
        validate_station_spec(&spec).unwrap();

        let mut state = StationRuntimeState::with_charge_counters(19);
        assert!(!state.is_semantic_key_unlocked(&spec, "11323af4:ability:ab3"));
        assert_eq!(state.apply_station(1), 1);
        assert!(state.is_semantic_key_unlocked(&spec, "11323af4:ability:ab3"));
        assert!(!state.is_creature(&spec));
        assert_eq!(state.active_creature_pt(&spec), None);
    }

    #[test]
    fn dual_tier_spacecraft_and_zero_power_clamping() {
        let spec = StationSpec {
            permanent_kind: StationPermanentKind::Spacecraft,
            is_legendary: true,
            printed_power: Some(6),
            printed_toughness: Some(7),
            activation_ability_id: "ability:ab1".to_string(),
            activation_cost: StationCostSpec::canonical(),
            activation_effect: StationEffectSpec::canonical(),
            tiers: vec![
                StationTierSpec {
                    minimum: 2,
                    power: None,
                    toughness: None,
                    keywords: vec![],
                    semantic_keys: vec!["hearthhull:ability:ab2".to_string()],
                },
                StationTierSpec {
                    minimum: 8,
                    power: Some(6),
                    toughness: Some(7),
                    keywords: vec![Keyword::Flying, Keyword::Haste, Keyword::Vigilance],
                    semantic_keys: vec![
                        "hearthhull:static:front:n3".to_string(),
                        "hearthhull:trigger:front:n4".to_string(),
                    ],
                },
            ],
            component_scopes: vec![],
        };
        validate_station_spec(&spec).unwrap();

        let mut state = StationRuntimeState::new();
        assert_eq!(state.apply_station(-2), 0);
        assert_eq!(state.charge_counters, 0);
        assert_eq!(state.station_activations, 1);

        state.apply_station(2);
        assert!(state.is_semantic_key_unlocked(&spec, "hearthhull:ability:ab2"));
        assert!(!state.is_creature(&spec));

        state.apply_station(6);
        assert!(state.is_creature(&spec));
        assert_eq!(state.active_creature_pt(&spec), Some((6, 7)));
        assert_eq!(state.active_keywords(&spec).len(), 3);

        state.clear_on_zone_change();
        assert_eq!(state.charge_counters, 0);
        assert!(!state.is_creature(&spec));
    }

    #[test]
    fn validator_rejects_planet_creature_stats_and_bad_thresholds() {
        let mut planet = StationSpec {
            permanent_kind: StationPermanentKind::Planet,
            is_legendary: false,
            printed_power: None,
            printed_toughness: None,
            activation_ability_id: "ability:ab2".to_string(),
            activation_cost: StationCostSpec::canonical(),
            activation_effect: StationEffectSpec::canonical(),
            tiers: vec![StationTierSpec {
                minimum: 12,
                power: None,
                toughness: None,
                keywords: vec![],
                semantic_keys: vec!["planet:ability:ab3".to_string()],
            }],
            component_scopes: vec![],
        };
        validate_station_spec(&planet).unwrap();

        planet.tiers[0].power = Some(4);
        planet.tiers[0].toughness = Some(4);
        assert!(matches!(
            validate_station_spec(&planet),
            Err(StationError::PlanetCannotGrantCreatureStats { minimum: 12 })
        ));

        let mut bad_order = planet;
        bad_order.permanent_kind = StationPermanentKind::Spacecraft;
        bad_order.tiers = vec![
            StationTierSpec {
                minimum: 8,
                power: None,
                toughness: None,
                keywords: vec![],
                semantic_keys: vec!["k1".to_string()],
            },
            StationTierSpec {
                minimum: 8,
                power: None,
                toughness: None,
                keywords: vec![],
                semantic_keys: vec!["k2".to_string()],
            },
        ];
        assert!(matches!(
            validate_station_spec(&bad_order),
            Err(StationError::InvalidThresholdOrder {
                previous: 8,
                current: 8
            })
        ));
    }

    #[test]
    fn schema_v6_gate_and_standalone_parsers_fail_closed() {
        assert_eq!(
            require_station_schema_v6(5),
            Err(StationError::SchemaVersionTooLow {
                required: 6,
                actual: 5
            })
        );
        assert_eq!(require_station_schema_v6(6), Ok(()));

        assert!(parse_station_cost(&json!({
            "k": "station",
            "n": 1,
            "other": 0,
            "t": "creature",
            "z": "battlefield"
        }))
        .is_err());

        assert!(parse_station_effect(&json!({
            "op": "station",
            "amount": "$wrong",
            "card": "$source.zone_object",
            "source": "$source"
        }))
        .is_err());

        assert!(parse_station_symbol_handler(&json!({
            "event": "wrong.event",
            "handler_id": "continuous.characteristics.station-symbols.v1",
            "schema_version": 1,
            "symbols": []
        }))
        .is_err());

        assert!(parse_station_component_scope(&json!({
            "event": "characteristics.evaluate",
            "handler_id": "ability.static.component-scope.v1",
            "schema_version": 2,
            "fragment": {
                "kind": "static_component_scope",
                "value": {
                    "parent_semantic_key": "p",
                    "child_semantic_keys": ["c"],
                    "keywords": []
                }
            }
        }))
        .is_err());
    }
}
