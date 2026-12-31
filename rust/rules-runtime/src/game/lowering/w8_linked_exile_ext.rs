//! W8_HOOKLIST:
//! Additive Wave 8E submodule for extended `linked_exile_return (phase: exile)` shapes.
//! Covers all 28 commander-legal cards (29 findings) mined from
//! `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl` that are
//! rejected by the base Wave 4 lowerer in `linked_exile.rs` due to extended spec fields,
//! scopes, timings, or higher `spec.schema_version` semantics.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_linked_exile_ext;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/linked_exile.rs`:
//!    - Before failing closed on non-empty `entry_counters` / `keywords`, `same_name_scope`,
//!      `announced_opponents`, `public_end_step_scope`, extended `batch_departure_scope`,
//!      extended `timing` (`next_combat`, `controller_next_end_step`, `owner_next_end_step`,
//!      `opponent_monarch`), or higher `spec.schema_version` (`12`, `13`, `17`, `20`), call:
//!      `w8_linked_exile_ext::is_extended_linked_exile_node(map)` and
//!      `w8_linked_exile_ext::lower_linked_exile_setup_ext(ctx, map, targets)`.
//!    - Note: wiring into `Operation::LinkedExileSetup` / `Operation::ReturnLinkedExiled`
//!      requires extending the runtime IR contract in `artifacts/instruction.rs` to carry
//!      `entry_counters`, `keywords`, sweep/same-name subjects, extended lifetimes, and
//!      extra return semantics without dropping oracle clauses.
//!
//! 3. Observed corpus breakdown (28 commander-legal cards, 29 findings):
//!    - `entry_counters` (7 cards, sv=1, `cards: "$targets"`):
//!      * `immediate`: Daydream, Lilysplash Mentor, Planar Incision, Spaceshift (`[["+1/+1", 1]]`)
//!      * `next_end_step`: Long Road Home, Otherworldly Journey (`[["+1/+1", 1]]`),
//!        Salvation Swan (`[["flying", 1]]`)
//!    - `keywords` (1 card directly, sv=1, `cards: "$targets"`):
//!      * `immediate`: Justiciar's Portal (`["First Strike"]`)
//!      (Plus Legion's Initiative carries `["Haste"]` with `timing: "next_combat"`, sv=10.)
//!    - `same_name_scope` (2 cards, sv=5, `timing: "source_departure"`, `cards: "$targets"`):
//!      * `opponents`: Banishment
//!      * `anchor_controller`: Deputy of Detention
//!    - `announced_opponents` (3 cards, sv=6, `timing: "source_departure"`, `cards: "$targets"`):
//!      * Bronzebeak Foragers, Celebrate the Mountain-king, Grasp of Fate
//!    - `public_end_step_scope` (3 cards, `timing: "next_end_step"`):
//!      * `controlled_creatures` (sv=9, `cards: "$controller"`): Ghostway
//!      * `target_player_nonlands` (sv=9, `cards: "$target.0"`): Sudden Disappearance
//!      * `all_creatures` (sv=14, `cards: "$controller"`): Planar Guide
//!    - `batch_departure_scope` (2 extended cards + 1 upstream target-count card, sv=7, `timing: "linked_ability"`):
//!      * `all_lands` (`tapped: true`): Realm Razer
//!      * `other_controlled_permanents` (`tapped: false`): Worldgorger Dragon
//!      * `two_target_lands` (`tapped: false`): Petradon (upstream `targets.rs` returned 1 land target)
//!    - Extended `timing` (4 cards):
//!      * `next_combat` (sv=10, `cards: "$controller"`, `keywords: ["Haste"]`): Legion's Initiative
//!      * `controller_next_end_step` (sv=15, `cards: "$controller"`): Necropotence
//!      * `owner_next_end_step` (sv=22, `cards: "$targets"`): The Eternal Wanderer
//!      * `opponent_monarch` (sv=24, `cards: "$targets"`): Palace Jailer
//!    - Higher `spec.schema_version` extra semantics (4 cards):
//!      * sv=12 (`next_end_step`): Semester's End (conditional +1/+1 or loyalty counters)
//!      * sv=13 (`next_end_step`): Teferi's Time Twist (conditional +1/+1 counter if creature)
//!      * sv=17 (`immediate`): Essence Flux (post-return Spirit +1/+1 counter)
//!      * sv=20 (`source_departure`): Hostage Taker (conditional cast from exile with any mana)
//!    - Upstream `targets.rs` mismatch (1 card, 2 findings, base sv=2 `source_departure`):
//!      * Battle at the Helvault (chapters 1 & 2, `distinct_controllers`, `any_number`)
//!
//! Zero card-name dispatch, zero silent fallbacks, zero modifications to existing files.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::game::artifacts::Keyword;
use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::CounterKind;
use crate::game::state::ExileLinkLifetime;

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::quantities::{lower_counter_kind, lower_modifier_keywords};

const EXILE_KEYS: &[&str] = &["op", "phase", "binding_id", "cards", "spec"];

const REQUIRED_SPEC_KEYS: &[&str] = &[
    "controller",
    "entry_counters",
    "keywords",
    "schema_version",
    "tapped",
    "timing",
];

const OPTIONAL_SPEC_KEYS: &[&str] = &[
    "announced_opponents",
    "batch_departure_scope",
    "destination",
    "fading_scope",
    "public_end_step_scope",
    "same_name_scope",
    "transformed",
];

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k)) {
        Ok(())
    } else {
        Err(err(format!(
            "{label} has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("{label} field `{key}` must be a string")))
}

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_bool()
        .ok_or_else(|| err(format!("{label} field `{key}` must be a boolean")))
}

fn req_u16(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_u64()
        .and_then(|n| u16::try_from(n).ok())
        .ok_or_else(|| err(format!("{label} field `{key}` must be a u16 integer")))
}

fn validate_ext_spec_keys(spec: &Map<String, Value>) -> LoweringResult<()> {
    for key in spec.keys() {
        if !REQUIRED_SPEC_KEYS.contains(&key.as_str())
            && !OPTIONAL_SPEC_KEYS.contains(&key.as_str())
        {
            return Err(err(format!(
                "linked_exile_return (phase: exile) ext spec has unsupported field `{key}`"
            )));
        }
    }
    for key in REQUIRED_SPEC_KEYS {
        if !spec.contains_key(*key) {
            return Err(err(format!(
                "linked_exile_return (phase: exile) ext spec missing required field `{key}`"
            )));
        }
    }
    Ok(())
}

/// A counter placed on each returned object as it re-enters the battlefield.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct LinkedExileEntryCounter {
    pub kind: CounterKind,
    pub count: u32,
}

/// Scope for CR 610.3 `same_name_scope` exile-until-source-leaves effects.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedExileSameNameScope {
    /// Exiles the target and all other nonland permanents opponents control with that name.
    Opponents,
    /// Exiles the target and all other nonland permanents its controller controls with that name.
    AnchorController,
}

/// Scope for public next-end-step sweep-and-return effects.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedExilePublicEndStepScope {
    /// Exiles all creatures controlled by the actor and returns them at next end step.
    ControlledCreatures,
    /// Exiles all nonland permanents controlled by target player and returns them at next end step.
    TargetPlayerNonlands,
    /// Exiles all creatures on the battlefield and returns them at next end step.
    AllCreatures,
}

/// Extended `batch_departure_scope` for CR 607.2a linked-ability return effects.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedExileBatchDepartureScope {
    /// Exiles two target lands (already accepted by base lowerer when targets.len() == 2).
    TwoTargetLands,
    /// Exiles all lands on the battlefield and returns them tapped when source leaves.
    AllLands,
    /// Exiles all other permanents controlled by the actor and returns them when source leaves.
    OtherControlledPermanents,
}

/// Extended `spec.timing` values covering both base and Wave 8E shapes.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedExileTimingExt {
    Immediate { schema_version: u16 },
    NextEndStep { schema_version: u16 },
    SourceDeparture { schema_version: u16 },
    LinkedAbility { schema_version: u16 },
    NextCombat,
    ControllerNextEndStep,
    OwnerNextEndStep,
    OpponentMonarch,
}

impl LinkedExileTimingExt {
    pub fn as_str(&self) -> &'static str {
        match self {
            Self::Immediate { .. } => "immediate",
            Self::NextEndStep { .. } => "next_end_step",
            Self::SourceDeparture { .. } => "source_departure",
            Self::LinkedAbility { .. } => "linked_ability",
            Self::NextCombat => "next_combat",
            Self::ControllerNextEndStep => "controller_next_end_step",
            Self::OwnerNextEndStep => "owner_next_end_step",
            Self::OpponentMonarch => "opponent_monarch",
        }
    }

    pub fn base_lifetime(&self) -> Option<ExileLinkLifetime> {
        match self {
            Self::SourceDeparture { .. } => Some(ExileLinkLifetime::ReturnOnSourceDeparture),
            Self::LinkedAbility { .. } | Self::Immediate { .. } | Self::NextEndStep { .. } => {
                Some(ExileLinkLifetime::LinkedSourceEffect)
            }
            Self::NextCombat
            | Self::ControllerNextEndStep
            | Self::OwnerNextEndStep
            | Self::OpponentMonarch => None,
        }
    }
}

/// Controller under which returned objects re-enter the battlefield.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedExileController {
    Owner,
    Actor,
}

/// Destination zone for returned objects.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedExileDestination {
    Battlefield,
    Hand,
}

/// Extended subject binding for `linked_exile_return (phase: exile)`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedExileSubjectExt {
    Targets { slots: Vec<u8> },
    SourceObject,
    ControllerSweep,
    SameNameSweep {
        anchor_slot: u8,
        scope: LinkedExileSameNameScope,
    },
    TargetPlayerNonlands {
        player_slot: u8,
    },
    BatchAllLands,
    BatchOtherControlledPermanents,
}

/// Additional oracle semantics encoded by higher `spec.schema_version` values.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedExileSemanticsExt {
    /// Standard linked exile/return semantics (no extra post-return rule).
    Standard,
    /// `spec.schema_version == 12` (`next_end_step`): conditional +1/+1 or loyalty counters on return.
    ConditionalPermanentCounters,
    /// `spec.schema_version == 13` (`next_end_step`): conditional +1/+1 counter if returned as a creature.
    ConditionalCreatureCounter,
    /// `spec.schema_version == 17` (`immediate`): post-return +1/+1 counter if returned object is a Spirit.
    PostReturnSpiritCounter,
    /// `spec.schema_version == 20` (`source_departure`): conditional cast from exile with mana of any type.
    ConditionalExileCastAnyMana,
}

/// Strict, validated Wave 8E representation of an extended `linked_exile_return (phase: exile)` node.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct LinkedExileSetupExtSpec {
    pub binding_id: String,
    pub timing: LinkedExileTimingExt,
    pub subject: LinkedExileSubjectExt,
    pub controller: LinkedExileController,
    pub destination: LinkedExileDestination,
    pub tapped: bool,
    pub entry_counters: Vec<LinkedExileEntryCounter>,
    pub keywords: Vec<Keyword>,
    pub same_name_scope: Option<LinkedExileSameNameScope>,
    pub announced_opponents: bool,
    pub public_end_step_scope: Option<LinkedExilePublicEndStepScope>,
    pub batch_departure_scope: Option<LinkedExileBatchDepartureScope>,
    pub transformed: bool,
    pub extra_semantics: LinkedExileSemanticsExt,
}

impl LinkedExileSetupExtSpec {
    /// Validates internal cross-field invariants that must hold regardless of JSON origin.
    pub fn validate(&self) -> LoweringResult<()> {
        if self.binding_id.is_empty() {
            return Err(err("linked_exile_ext requires non-empty `binding_id`"));
        }
        if self.transformed {
            return Err(err(
                "linked_exile_ext with `transformed: true` is not supported",
            ));
        }
        if self.tapped && self.destination == LinkedExileDestination::Hand {
            return Err(err(
                "linked_exile_ext returned to hand cannot enter tapped",
            ));
        }
        if self.destination == LinkedExileDestination::Hand
            && (!self.entry_counters.is_empty() || !self.keywords.is_empty())
        {
            return Err(err(
                "linked_exile_ext returned to hand cannot carry entry_counters or keywords",
            ));
        }

        // Mutually exclusive scope flags.
        let scope_count = usize::from(self.same_name_scope.is_some())
            + usize::from(self.announced_opponents)
            + usize::from(self.public_end_step_scope.is_some())
            + usize::from(self.batch_departure_scope.is_some());
        if scope_count > 1 {
            return Err(err(
                "linked_exile_ext scopes (`same_name_scope`, `announced_opponents`, `public_end_step_scope`, `batch_departure_scope`) are mutually exclusive",
            ));
        }

        for ec in &self.entry_counters {
            if ec.count == 0 {
                return Err(err(
                    "linked_exile_ext `entry_counters` count must be positive",
                ));
            }
        }
        Ok(())
    }

    /// Returns `true` when this spec requires at least one extension beyond base `Operation::LinkedExileSetup`.
    pub fn requires_extension(&self) -> bool {
        !self.entry_counters.is_empty()
            || !self.keywords.is_empty()
            || self.same_name_scope.is_some()
            || self.announced_opponents
            || self.public_end_step_scope.is_some()
            || matches!(
                self.batch_departure_scope,
                Some(
                    LinkedExileBatchDepartureScope::AllLands
                        | LinkedExileBatchDepartureScope::OtherControlledPermanents
                )
            )
            || self.timing.base_lifetime().is_none()
            || self.extra_semantics != LinkedExileSemanticsExt::Standard
    }
}

/// Fast predicate indicating whether a `linked_exile_return (phase: exile)` node uses
/// any Wave 8E extended shape that the base `linked_exile.rs` lowerer rejects.
pub fn is_extended_linked_exile_node(map: &Map<String, Value>) -> bool {
    if map.get("op").and_then(Value::as_str) != Some("linked_exile_return")
        || map.get("phase").and_then(Value::as_str) != Some("exile")
    {
        return false;
    }
    let Some(spec) = map.get("spec").and_then(Value::as_object) else {
        return false;
    };
    let has_non_empty_array = |key: &str| {
        spec.get(key)
            .and_then(Value::as_array)
            .is_some_and(|arr| !arr.is_empty())
    };
    let has_ext_timing = matches!(
        spec.get("timing").and_then(Value::as_str),
        Some("next_combat" | "controller_next_end_step" | "owner_next_end_step" | "opponent_monarch")
    );
    let has_ext_batch = matches!(
        spec.get("batch_departure_scope").and_then(Value::as_str),
        Some("all_lands" | "other_controlled_permanents")
    );
    let has_ext_sv = matches!(
        (
            spec.get("timing").and_then(Value::as_str),
            spec.get("schema_version").and_then(Value::as_u64),
        ),
        (Some("next_end_step"), Some(12 | 13))
            | (Some("immediate"), Some(17))
            | (Some("source_departure"), Some(20))
    );
    has_non_empty_array("entry_counters")
        || has_non_empty_array("keywords")
        || spec.contains_key("same_name_scope")
        || spec.contains_key("announced_opponents")
        || spec.contains_key("public_end_step_scope")
        || has_ext_timing
        || has_ext_batch
        || has_ext_sv
}

/// Strictly parses `spec.entry_counters` entries of shape `[counter_name, positive_count]`.
pub fn parse_entry_counters(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<Vec<LinkedExileEntryCounter>> {
    let arr = raw
        .as_array()
        .ok_or_else(|| err("linked_exile_ext field `entry_counters` must be an array"))?;
    let mut out = Vec::with_capacity(arr.len());
    let mut seen = BTreeSet::new();
    for item in arr {
        let pair = item.as_array().ok_or_else(|| {
            err("linked_exile_ext `entry_counters[]` must be a `[counter_name, count]` pair")
        })?;
        if pair.len() != 2 {
            return Err(err(format!(
                "linked_exile_ext `entry_counters[]` must have length 2, got {}",
                pair.len()
            )));
        }
        let name = pair[0].as_str().ok_or_else(|| {
            err("linked_exile_ext `entry_counters[][0]` counter name must be a string")
        })?;
        let count_raw = pair[1].as_u64().ok_or_else(|| {
            err("linked_exile_ext `entry_counters[][1]` count must be a positive integer")
        })?;
        let count = u32::try_from(count_raw)
            .ok()
            .filter(|n| *n > 0)
            .ok_or_else(|| {
                err(format!(
                    "linked_exile_ext `entry_counters[][1]` count must be in 1..={}, got {count_raw}",
                    u32::MAX
                ))
            })?;
        let kind = lower_counter_kind(name, schema_version)?;
        if !seen.insert(kind.name()) {
            return Err(err(format!(
                "linked_exile_ext `entry_counters` contains duplicate counter kind `{}`",
                kind.name()
            )));
        }
        out.push(LinkedExileEntryCounter { kind, count });
    }
    Ok(out)
}

/// Strictly parses `spec.keywords` using the crate's typed keyword lowering helper.
pub fn parse_entry_keywords(raw: &Value, schema_version: u16) -> LoweringResult<Vec<Keyword>> {
    lower_modifier_keywords(raw, schema_version)
}

fn parse_same_name_scope(
    spec: &Map<String, Value>,
    timing: &str,
    spec_sv: u16,
    cards: &str,
    targets: &[TargetRequirement],
    is_spell_source: bool,
) -> LoweringResult<Option<LinkedExileSameNameScope>> {
    let Some(raw) = spec.get("same_name_scope") else {
        return Ok(None);
    };
    let scope = match raw
        .as_str()
        .ok_or_else(|| err("linked_exile_ext `same_name_scope` must be a string"))?
    {
        "opponents" => LinkedExileSameNameScope::Opponents,
        "anchor_controller" => LinkedExileSameNameScope::AnchorController,
        other => {
            return Err(err(format!(
                "linked_exile_ext has unsupported `same_name_scope` `{other}`"
            )));
        }
    };
    if timing != "source_departure" {
        return Err(err(
            "linked_exile_ext `same_name_scope` requires spec.timing `source_departure`",
        ));
    }
    if spec_sv != 5 {
        return Err(err(format!(
            "linked_exile_ext `same_name_scope` requires spec.schema_version 5, got {spec_sv}"
        )));
    }
    if is_spell_source {
        return Err(err(
            "linked_exile_ext `same_name_scope` requires a non-spell source ability",
        ));
    }
    if cards != "$targets" || targets.len() != 1 {
        return Err(err(format!(
            "linked_exile_ext `same_name_scope` requires `cards: \"$targets\"` with exactly 1 anchor target, got cards=`{cards}` targets={}",
            targets.len()
        )));
    }
    Ok(Some(scope))
}

fn parse_announced_opponents(
    spec: &Map<String, Value>,
    timing: &str,
    spec_sv: u16,
    cards: &str,
    is_spell_source: bool,
) -> LoweringResult<bool> {
    let Some(raw) = spec.get("announced_opponents") else {
        return Ok(false);
    };
    let flag = raw
        .as_bool()
        .ok_or_else(|| err("linked_exile_ext `announced_opponents` must be a boolean"))?;
    if !flag {
        return Err(err(
            "linked_exile_ext `announced_opponents` must be `true` when present",
        ));
    }
    if timing != "source_departure" {
        return Err(err(
            "linked_exile_ext `announced_opponents` requires spec.timing `source_departure`",
        ));
    }
    if spec_sv != 6 {
        return Err(err(format!(
            "linked_exile_ext `announced_opponents` requires spec.schema_version 6, got {spec_sv}"
        )));
    }
    if is_spell_source {
        return Err(err(
            "linked_exile_ext `announced_opponents` requires a non-spell source ability",
        ));
    }
    if cards != "$targets" {
        return Err(err(
            "linked_exile_ext `announced_opponents` requires `cards: \"$targets\"`",
        ));
    }
    Ok(true)
}

fn parse_public_end_step_scope(
    spec: &Map<String, Value>,
    timing: &str,
    spec_sv: u16,
    cards: &str,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<LinkedExilePublicEndStepScope>> {
    let Some(raw) = spec.get("public_end_step_scope") else {
        return Ok(None);
    };
    let scope = match raw
        .as_str()
        .ok_or_else(|| err("linked_exile_ext `public_end_step_scope` must be a string"))?
    {
        "controlled_creatures" => LinkedExilePublicEndStepScope::ControlledCreatures,
        "target_player_nonlands" => LinkedExilePublicEndStepScope::TargetPlayerNonlands,
        "all_creatures" => LinkedExilePublicEndStepScope::AllCreatures,
        other => {
            return Err(err(format!(
                "linked_exile_ext has unsupported `public_end_step_scope` `{other}`"
            )));
        }
    };
    if timing != "next_end_step" {
        return Err(err(
            "linked_exile_ext `public_end_step_scope` requires spec.timing `next_end_step`",
        ));
    }
    let expected_sv = match scope {
        LinkedExilePublicEndStepScope::ControlledCreatures
        | LinkedExilePublicEndStepScope::TargetPlayerNonlands => 9,
        LinkedExilePublicEndStepScope::AllCreatures => 14,
    };
    if spec_sv != expected_sv {
        return Err(err(format!(
            "linked_exile_ext `public_end_step_scope` requires spec.schema_version {expected_sv}, got {spec_sv}"
        )));
    }
    match scope {
        LinkedExilePublicEndStepScope::ControlledCreatures
        | LinkedExilePublicEndStepScope::AllCreatures => {
            if cards != "$controller" || !targets.is_empty() {
                return Err(err(
                    "linked_exile_ext sweep `public_end_step_scope` requires `cards: \"$controller\"` and no targets",
                ));
            }
        }
        LinkedExilePublicEndStepScope::TargetPlayerNonlands => {
            if cards != "$target.0" || targets.len() != 1 {
                return Err(err(format!(
                    "linked_exile_ext `target_player_nonlands` requires `cards: \"$target.0\"` and exactly 1 player target, got cards=`{cards}` targets={}",
                    targets.len()
                )));
            }
            if !matches!(targets[0], TargetRequirement::Player) {
                return Err(err(
                    "linked_exile_ext `target_player_nonlands` requires a player target",
                ));
            }
        }
    }
    Ok(Some(scope))
}

fn parse_batch_departure_scope(
    spec: &Map<String, Value>,
    timing: &str,
    spec_sv: u16,
    cards: &str,
    is_spell_source: bool,
    controller: LinkedExileController,
    destination: LinkedExileDestination,
) -> LoweringResult<Option<LinkedExileBatchDepartureScope>> {
    let Some(raw) = spec.get("batch_departure_scope") else {
        return Ok(None);
    };
    let scope = match raw
        .as_str()
        .ok_or_else(|| err("linked_exile_ext `batch_departure_scope` must be a string"))?
    {
        "two_target_lands" => LinkedExileBatchDepartureScope::TwoTargetLands,
        "all_lands" => LinkedExileBatchDepartureScope::AllLands,
        "other_controlled_permanents" => LinkedExileBatchDepartureScope::OtherControlledPermanents,
        other => {
            return Err(err(format!(
                "linked_exile_ext has unsupported `batch_departure_scope` `{other}`"
            )));
        }
    };
    if timing != "linked_ability" {
        return Err(err(
            "linked_exile_ext `batch_departure_scope` requires spec.timing `linked_ability`",
        ));
    }
    if spec_sv != 7 {
        return Err(err(format!(
            "linked_exile_ext `batch_departure_scope` requires spec.schema_version 7, got {spec_sv}"
        )));
    }
    if is_spell_source {
        return Err(err(
            "linked_exile_ext `batch_departure_scope` requires a non-spell source ability",
        ));
    }
    if controller != LinkedExileController::Owner {
        return Err(err(
            "linked_exile_ext `batch_departure_scope` requires spec.controller `owner`",
        ));
    }
    if destination != LinkedExileDestination::Battlefield {
        return Err(err(
            "linked_exile_ext `batch_departure_scope` requires battlefield destination",
        ));
    }
    if cards != "$targets" {
        return Err(err(
            "linked_exile_ext `batch_departure_scope` requires `cards: \"$targets\"`",
        ));
    }
    Ok(Some(scope))
}

/// Strictly validates and lowers an extended `linked_exile_return (phase: exile)` node
/// under schema version 6+ gating.
pub fn lower_linked_exile_setup_ext(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<LinkedExileSetupExtSpec> {
    if ctx.schema_version < 6 {
        return Err(err(
            "linked_exile_return (phase: exile) ext requires schema version 6+",
        ));
    }
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("linked_exile_ext lacks its checked source ability"))?;
    let is_spell_source = ability.event == "resolve" && ability.active_zone == "stack";

    if map.contains_key("graveyard_exile_sacrifice_return") {
        return Err(err(
            "linked_exile_ext with `graveyard_exile_sacrifice_return` is not supported",
        ));
    }
    require_exact_keys(map, EXILE_KEYS, "linked_exile_return (phase: exile) ext")?;

    if req_str(map, "op", "linked_exile_ext")? != "linked_exile_return" {
        return Err(err("linked_exile_ext op mismatch"));
    }
    if req_str(map, "phase", "linked_exile_ext")? != "exile" {
        return Err(err("lower_linked_exile_setup_ext requires `phase: \"exile\"`"));
    }
    let binding_id = req_str(map, "binding_id", "linked_exile_ext")?.to_string();
    if binding_id.is_empty() {
        return Err(err("linked_exile_ext requires non-empty `binding_id`"));
    }

    let spec = map
        .get("spec")
        .and_then(Value::as_object)
        .ok_or_else(|| err("linked_exile_ext `spec` must be an object"))?;
    validate_ext_spec_keys(spec)?;

    let timing_str = req_str(spec, "timing", "linked_exile_ext spec")?;
    let spec_sv = req_u16(spec, "schema_version", "linked_exile_ext spec")?;
    let controller = match req_str(spec, "controller", "linked_exile_ext spec")? {
        "owner" => LinkedExileController::Owner,
        "actor" => LinkedExileController::Actor,
        other => {
            return Err(err(format!(
                "linked_exile_ext has unsupported spec.controller `{other}`"
            )));
        }
    };
    let tapped = req_bool(spec, "tapped", "linked_exile_ext spec")?;
    let destination = match spec.get("destination") {
        None => LinkedExileDestination::Battlefield,
        Some(raw) => match raw
            .as_str()
            .ok_or_else(|| err("linked_exile_ext spec field `destination` must be a string"))?
        {
            "battlefield" => LinkedExileDestination::Battlefield,
            "hand" => LinkedExileDestination::Hand,
            other => {
                return Err(err(format!(
                    "linked_exile_ext has unsupported spec.destination `{other}`"
                )));
            }
        },
    };
    let transformed = match spec.get("transformed") {
        None => false,
        Some(raw) => raw
            .as_bool()
            .ok_or_else(|| err("linked_exile_ext spec field `transformed` must be a boolean"))?,
    };
    if transformed {
        return Err(err(
            "linked_exile_ext with `transformed: true` is not supported",
        ));
    }

    let cards = req_str(map, "cards", "linked_exile_ext")?;
    let same_name_scope =
        parse_same_name_scope(spec, timing_str, spec_sv, cards, targets, is_spell_source)?;
    let announced_opponents =
        parse_announced_opponents(spec, timing_str, spec_sv, cards, is_spell_source)?;
    let public_end_step_scope =
        parse_public_end_step_scope(spec, timing_str, spec_sv, cards, targets)?;
    let batch_departure_scope = parse_batch_departure_scope(
        spec,
        timing_str,
        spec_sv,
        cards,
        is_spell_source,
        controller,
        destination,
    )?;

    let (timing, extra_semantics) = match (timing_str, spec_sv) {
        ("immediate", 1) => (
            LinkedExileTimingExt::Immediate { schema_version: 1 },
            LinkedExileSemanticsExt::Standard,
        ),
        ("immediate", 17) => (
            LinkedExileTimingExt::Immediate { schema_version: 17 },
            LinkedExileSemanticsExt::PostReturnSpiritCounter,
        ),
        ("next_end_step", 1 | 9 | 14) => (
            LinkedExileTimingExt::NextEndStep {
                schema_version: spec_sv,
            },
            LinkedExileSemanticsExt::Standard,
        ),
        ("next_end_step", 12) => (
            LinkedExileTimingExt::NextEndStep { schema_version: 12 },
            LinkedExileSemanticsExt::ConditionalPermanentCounters,
        ),
        ("next_end_step", 13) => (
            LinkedExileTimingExt::NextEndStep { schema_version: 13 },
            LinkedExileSemanticsExt::ConditionalCreatureCounter,
        ),
        ("source_departure", 2 | 5 | 6) => (
            LinkedExileTimingExt::SourceDeparture {
                schema_version: spec_sv,
            },
            LinkedExileSemanticsExt::Standard,
        ),
        ("source_departure", 20) => (
            LinkedExileTimingExt::SourceDeparture { schema_version: 20 },
            LinkedExileSemanticsExt::ConditionalExileCastAnyMana,
        ),
        ("linked_ability", 3 | 7 | 8) => (
            LinkedExileTimingExt::LinkedAbility {
                schema_version: spec_sv,
            },
            LinkedExileSemanticsExt::Standard,
        ),
        ("next_combat", 10) => (
            LinkedExileTimingExt::NextCombat,
            LinkedExileSemanticsExt::Standard,
        ),
        ("controller_next_end_step", 15) => (
            LinkedExileTimingExt::ControllerNextEndStep,
            LinkedExileSemanticsExt::Standard,
        ),
        ("owner_next_end_step", 22) => (
            LinkedExileTimingExt::OwnerNextEndStep,
            LinkedExileSemanticsExt::Standard,
        ),
        ("opponent_monarch", 24) => (
            LinkedExileTimingExt::OpponentMonarch,
            LinkedExileSemanticsExt::Standard,
        ),
        _ => {
            return Err(err(format!(
                "linked_exile_ext unsupported timing/schema_version pair (`{timing_str}`, {spec_sv})"
            )));
        }
    };

    let entry_counters = parse_entry_counters(
        spec.get("entry_counters")
            .ok_or_else(|| err("linked_exile_ext spec missing `entry_counters`"))?,
        ctx.schema_version,
    )?;
    let keywords = parse_entry_keywords(
        spec.get("keywords")
            .ok_or_else(|| err("linked_exile_ext spec missing `keywords`"))?,
        ctx.schema_version,
    )?;

    let subject = if let Some(scope) = same_name_scope {
        LinkedExileSubjectExt::SameNameSweep {
            anchor_slot: 0,
            scope,
        }
    } else if let Some(scope) = public_end_step_scope {
        match scope {
            LinkedExilePublicEndStepScope::ControlledCreatures
            | LinkedExilePublicEndStepScope::AllCreatures => LinkedExileSubjectExt::ControllerSweep,
            LinkedExilePublicEndStepScope::TargetPlayerNonlands => {
                LinkedExileSubjectExt::TargetPlayerNonlands { player_slot: 0 }
            }
        }
    } else if let Some(scope) = batch_departure_scope {
        match scope {
            LinkedExileBatchDepartureScope::AllLands => LinkedExileSubjectExt::BatchAllLands,
            LinkedExileBatchDepartureScope::OtherControlledPermanents => {
                LinkedExileSubjectExt::BatchOtherControlledPermanents
            }
            LinkedExileBatchDepartureScope::TwoTargetLands => {
                if targets.len() != 2 {
                    return Err(err(format!(
                        "linked_exile_ext `two_target_lands` requires exactly 2 targets, got {}",
                        targets.len()
                    )));
                }
                LinkedExileSubjectExt::Targets { slots: vec![0, 1] }
            }
        }
    } else {
        match cards {
            "$controller" => {
                if !matches!(
                    timing,
                    LinkedExileTimingExt::NextCombat | LinkedExileTimingExt::ControllerNextEndStep
                ) {
                    return Err(err(format!(
                        "linked_exile_ext `cards: \"$controller\"` is not valid for timing `{}`",
                        timing.as_str()
                    )));
                }
                LinkedExileSubjectExt::ControllerSweep
            }
            "$targets" => {
                if targets.is_empty() && !announced_opponents {
                    return Err(err(
                        "linked_exile_ext `cards: \"$targets\"` requires at least one target",
                    ));
                }
                if targets.len() > usize::from(u8::MAX) {
                    return Err(err("linked_exile_ext target count exceeds u8 slot range"));
                }
                LinkedExileSubjectExt::Targets {
                    slots: (0..targets.len() as u8).collect(),
                }
            }
            "$target.0" => {
                if targets.len() != 1 {
                    return Err(err(format!(
                        "linked_exile_ext `cards: \"$target.0\"` requires exactly 1 target, got {}",
                        targets.len()
                    )));
                }
                LinkedExileSubjectExt::Targets { slots: vec![0] }
            }
            "$source.zone_object" => {
                if !targets.is_empty() {
                    return Err(err(
                        "linked_exile_ext `cards: \"$source.zone_object\"` does not accept targets",
                    ));
                }
                if is_spell_source {
                    return Err(err(
                        "linked_exile_ext `cards: \"$source.zone_object\"` is invalid on a resolving spell",
                    ));
                }
                LinkedExileSubjectExt::SourceObject
            }
            other => {
                return Err(err(format!(
                    "linked_exile_ext has unsupported `cards` binding `{other}`"
                )));
            }
        }
    };

    let result = LinkedExileSetupExtSpec {
        binding_id,
        timing,
        subject,
        controller,
        destination,
        tapped,
        entry_counters,
        keywords,
        same_name_scope,
        announced_opponents,
        public_end_step_scope,
        batch_departure_scope,
        transformed,
        extra_semantics,
    };
    result.validate()?;
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, effect: Value) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![effect],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Instant"
            } else {
                "Enchantment"
            }
            .to_string(),
            mana_cost: Some("{2}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn lower_ext(
        schema_version: u16,
        event: &str,
        zone: &str,
        node: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<LinkedExileSetupExtSpec> {
        let (record, program) = make_ctx_data(event, zone, node.clone());
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        lower_linked_exile_setup_ext(&ctx, node.as_object().unwrap(), targets)
    }

    fn exile_node(binding_id: &str, cards: &str, spec: Value) -> Value {
        json!({
            "op": "linked_exile_return",
            "phase": "exile",
            "binding_id": binding_id,
            "cards": cards,
            "spec": spec,
        })
    }

    #[test]
    fn lowers_entry_counters_plus_one_and_flying() {
        // Long Road Home / Otherworldly Journey shape
        let lrh = exile_node(
            "blink:long-road-home",
            "$targets",
            json!({
                "controller": "owner",
                "entry_counters": [["+1/+1", 1]],
                "keywords": [],
                "schema_version": 1,
                "tapped": false,
                "timing": "next_end_step",
            }),
        );
        assert!(is_extended_linked_exile_node(lrh.as_object().unwrap()));
        let spec = lower_ext(6, "resolve", "stack", lrh, &[TargetRequirement::Creature]).unwrap();
        assert_eq!(spec.entry_counters.len(), 1);
        assert_eq!(spec.entry_counters[0].kind, CounterKind::PlusOnePlusOne);
        assert_eq!(spec.entry_counters[0].count, 1);
        assert!(spec.requires_extension());

        // Salvation Swan shape (flying counter)
        let swan = exile_node(
            "blink:salvation-swan",
            "$targets",
            json!({
                "controller": "owner",
                "entry_counters": [["flying", 1]],
                "keywords": [],
                "schema_version": 1,
                "tapped": false,
                "timing": "next_end_step",
            }),
        );
        let swan_spec = lower_ext(
            6,
            "permanent.enter",
            "battlefield",
            swan,
            &[TargetRequirement::Creature],
        )
        .unwrap();
        assert_eq!(swan_spec.entry_counters[0].count, 1);

        // Zero count rejected strictly
        let bad = exile_node(
            "blink:bad",
            "$targets",
            json!({
                "controller": "owner",
                "entry_counters": [["+1/+1", 0]],
                "keywords": [],
                "schema_version": 1,
                "tapped": false,
                "timing": "immediate",
            }),
        );
        assert!(lower_ext(6, "resolve", "stack", bad, &[TargetRequirement::Creature]).is_err());
    }

    #[test]
    fn lowers_keywords_and_next_combat() {
        // Justiciar's Portal shape
        let portal = exile_node(
            "blink:justiciars-portal",
            "$targets",
            json!({
                "controller": "owner",
                "entry_counters": [],
                "keywords": ["First Strike"],
                "schema_version": 1,
                "tapped": false,
                "timing": "immediate",
            }),
        );
        let spec =
            lower_ext(6, "resolve", "stack", portal, &[TargetRequirement::Creature]).unwrap();
        assert_eq!(spec.keywords, vec![Keyword::FirstStrike]);

        // Legion's Initiative shape
        let legion = exile_node(
            "blink:legions-initiative",
            "$controller",
            json!({
                "controller": "owner",
                "entry_counters": [],
                "keywords": ["Haste"],
                "schema_version": 10,
                "tapped": false,
                "timing": "next_combat",
            }),
        );
        let legion_spec = lower_ext(6, "activate", "battlefield", legion, &[]).unwrap();
        assert_eq!(legion_spec.timing, LinkedExileTimingExt::NextCombat);
        assert_eq!(legion_spec.subject, LinkedExileSubjectExt::ControllerSweep);
        assert_eq!(legion_spec.keywords, vec![Keyword::Haste]);
    }

    #[test]
    fn lowers_same_name_scope_and_announced_opponents() {
        // Deputy of Detention shape
        let deputy = exile_node(
            "blink:deputy",
            "$targets",
            json!({
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "same_name_scope": "anchor_controller",
                "schema_version": 5,
                "tapped": false,
                "timing": "source_departure",
            }),
        );
        let deputy_spec = lower_ext(
            6,
            "permanent.enter.self",
            "battlefield",
            deputy,
            &[TargetRequirement::Creature],
        )
        .unwrap();
        assert_eq!(
            deputy_spec.subject,
            LinkedExileSubjectExt::SameNameSweep {
                anchor_slot: 0,
                scope: LinkedExileSameNameScope::AnchorController,
            }
        );

        // Grasp of Fate shape
        let grasp = exile_node(
            "blink:grasp-of-fate",
            "$targets",
            json!({
                "announced_opponents": true,
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 6,
                "tapped": false,
                "timing": "source_departure",
            }),
        );
        let grasp_spec = lower_ext(6, "permanent.enter.self", "battlefield", grasp.clone(), &[])
            .unwrap();
        assert!(grasp_spec.announced_opponents);

        // Spell source rejected for announced_opponents
        assert!(lower_ext(6, "resolve", "stack", grasp, &[]).is_err());
    }

    #[test]
    fn lowers_public_end_step_and_batch_departure_scopes() {
        // Ghostway shape
        let ghostway = exile_node(
            "blink:ghostway",
            "$controller",
            json!({
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "public_end_step_scope": "controlled_creatures",
                "schema_version": 9,
                "tapped": false,
                "timing": "next_end_step",
            }),
        );
        let gw_spec = lower_ext(6, "resolve", "stack", ghostway, &[]).unwrap();
        assert_eq!(
            gw_spec.public_end_step_scope,
            Some(LinkedExilePublicEndStepScope::ControlledCreatures)
        );

        // Sudden Disappearance shape
        let sudden = exile_node(
            "blink:sudden-disappearance",
            "$target.0",
            json!({
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "public_end_step_scope": "target_player_nonlands",
                "schema_version": 9,
                "tapped": false,
                "timing": "next_end_step",
            }),
        );
        let sd_spec =
            lower_ext(6, "resolve", "stack", sudden, &[TargetRequirement::Player]).unwrap();
        assert_eq!(
            sd_spec.subject,
            LinkedExileSubjectExt::TargetPlayerNonlands { player_slot: 0 }
        );

        // Realm Razer shape (`all_lands`, `tapped: true`)
        let razer = exile_node(
            "ability-exile:realm-razer",
            "$targets",
            json!({
                "batch_departure_scope": "all_lands",
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 7,
                "tapped": true,
                "timing": "linked_ability",
            }),
        );
        let rr_spec = lower_ext(6, "permanent.enter.self", "battlefield", razer, &[]).unwrap();
        assert_eq!(rr_spec.subject, LinkedExileSubjectExt::BatchAllLands);
        assert!(rr_spec.tapped);
    }

    #[test]
    fn enforces_schema_v6_gating_and_higher_spec_semantics() {
        let essence_flux = exile_node(
            "blink:post-return-spirit-counter",
            "$targets",
            json!({
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 17,
                "tapped": false,
                "timing": "immediate",
            }),
        );
        assert!(
            lower_ext(
                5,
                "resolve",
                "stack",
                essence_flux.clone(),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        let ef_spec = lower_ext(
            6,
            "resolve",
            "stack",
            essence_flux,
            &[TargetRequirement::Creature],
        )
        .unwrap();
        assert_eq!(
            ef_spec.extra_semantics,
            LinkedExileSemanticsExt::PostReturnSpiritCounter
        );
    }
}
