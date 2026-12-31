//! W8_HOOKLIST:
//! Additive Wave 8S zero-compile blueprint module (`w8_rt_blueprints_a`) specifying
//! concrete, strictly-typed Wave 9 implementation blueprints, exhaustive validators,
//! state-mutation / hidden-info / rollback invariant checkers, and 8 focused unit tests
//! for the Top 6 `ge50` trigger & source-modifier families:
//!   1. `step.begin` trigger envelopes (282 findings)
//!   2. `source modifier $source.zone_object` (207 findings)
//!   3. `creature.attacks` trigger envelopes (191 findings)
//!   4. `permanent.enter.self` trigger envelopes (172 findings)
//!   5. `spell.cast` trigger envelopes (157 findings)
//!   6. `permanent.enter` trigger envelopes (96 findings)
//!
//! Hook list for Wave 9 wiring (do NOT modify any existing file in Wave 8S):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      `#[allow(dead_code)]`
//!      `pub mod w8_rt_blueprints_a;`
//! 2. `rust/rules-runtime/src/game/artifacts/quantity.rs`:
//!      Add the missing `TurnMetric` variants listed in `StepBeginHistoryMetric` and the
//!      missing `PublicCondition` variants referenced by `StepBeginInterveningBlueprint` /
//!      `EnterSelfFact`.
//! 3. `rust/rules-runtime/src/game/events/subscriptions.rs`:
//!      - Note reconciliation: `SourceRoster::Command` ALREADY exists in
//!        `events::subscriptions::SourceRoster` (do NOT re-add).
//!      - Add `StepPlayer::AttachedPermanentController { required_type: Option<CardType> }`
//!        and `StepPlayer::AttachedPlayer`.
//!      - Add `InterveningCondition::Public(PublicCondition)`.
//!      - Add missing `AttackSubject` variants (keeping `SourceAttackingOpponentWithMostLife`
//!        strictly separate from `AttackSubject::SourceAttackingMostLife`, which scans all
//!        `state.live_seats()` including the controller).
//!      - Add `Timing::BecameTarget`, `Timing::RoomFullyUnlocked`, `Timing::EnterGraveyard`
//!        (distinct from `ZoneTiming::PutIntoGraveyard`, which observes `BeforeDeparture`),
//!        and `entering_face_down` / `chosen_creature_type` qualifiers on `Timing::Zone`.
//! 4. `rust/rules-runtime/src/game/artifacts/instruction.rs` & `layers/modifiers.rs`:
//!      - Note reconciliation: `Duration::UntilSourceLeavesOrUntaps` and
//!        `Duration::UntilNextTurn` already exist in `layers/modifiers.rs`; Wave 9 multi-target
//!        and tapped-source riders reuse those continuity invariants.
//!      - Add `Operation::ModifyTargets`, `Operation::SetTargetsColors`,
//!        `Operation::SwitchTargetsPowerToughness`, `Operation::ModifyPredicateWhileSourceTapped`,
//!        and `Operation::AnimateTargetWhileSourceTapped`.
//! 5. `rust/rules-runtime/src/game/artifacts/trigger.rs` & `events/occurrences.rs`:
//!      - Assign disjoint stage IDs in `TriggerEvent::is_closed()` matching `ObservationStage`
//!        so `SourceOrAttachedCreature` and multi-event branches never collide on stage 2.
//!      - Bind every mutation, entry designation, and delayed trigger receipt to a pinned
//!        `ObjectRef` incarnation and reversible undo token.
//!
//! Safety guarantees:
//! - Zero `todo!`, zero `unimplemented!`, zero silent clause drops.
//! - Uses a local 2-arg `has_exact_keys(map, expected)`.
//! - Verified read-only against `artifacts/trigger.rs`, `artifacts/instruction.rs`,
//!   `artifacts/quantity.rs`, `events.rs`, `events/subscriptions.rs`, `events/occurrences.rs`,
//!   `layers.rs`, `layers/modifiers.rs`, `scheduler/types.rs`, and `state.rs`.

use std::collections::BTreeSet;
use std::fmt;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u32};
use crate::game::artifacts::quantity::{
    MAX_PUBLIC_CONDITION_CHILDREN, MAX_PUBLIC_CONDITION_DEPTH, ZoneScope,
};
use crate::game::artifacts::trigger::PlayerRelation;
use crate::game::artifacts::{CardType, Keyword, ManaColor};
use crate::game::events::{Cardinality, SourceRoster, UsageLimit};
use crate::game::scheduler::Step;
use crate::game::state::{ObjectRef, Zone};

// ---------------------------------------------------------------------------
// Local strict JSON helper (2-arg form)
// ---------------------------------------------------------------------------

/// Return true if and only if `map` contains the exact key set `expected`.
fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn is_valid_normalized_token(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 64
        && value.trim() == value
        && value.bytes().all(|b| {
            b.is_ascii_lowercase()
                || b.is_ascii_digit()
                || matches!(b, b'+' | b'-' | b'/' | b'_' | b' ')
        })
}

fn is_valid_counter_name(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 64
        && value.trim() == value
        && value.to_lowercase() == value
        && value.bytes().all(|b| {
            b.is_ascii_lowercase()
                || b.is_ascii_digit()
                || matches!(b, b'+' | b'-' | b'/' | b' ')
        })
}

fn is_valid_bargain_cost_instance(raw: &str) -> bool {
    let mut parts = raw.split(':');
    let (Some(face), Some(kind), Some(index_raw), None) =
        (parts.next(), parts.next(), parts.next(), parts.next())
    else {
        return false;
    };
    if kind != "bargain" || face.is_empty() {
        return false;
    }
    if !face
        .bytes()
        .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
    {
        return false;
    }
    matches!(index_raw.parse::<u32>(), Ok(n) if n >= 1)
}

fn validate_unique_keywords(keywords: &[Keyword]) -> BlueprintResult<()> {
    let mut seen = BTreeSet::new();
    for kw in keywords {
        if !seen.insert(*kw) {
            return Err(BlueprintError::new(
                "duplicate_keyword",
                format!("modifier contains duplicate keyword `{kw:?}`"),
            ));
        }
    }
    Ok(())
}

fn validate_unique_colors(colors: &[ManaColor], reject_colorless: bool) -> BlueprintResult<()> {
    let mut seen = BTreeSet::new();
    for color in colors {
        if reject_colorless && *color == ManaColor::Colorless {
            return Err(BlueprintError::new(
                "colorless_not_allowed",
                "set_colors cannot include ManaColor::Colorless",
            ));
        }
        if !seen.insert(*color) {
            return Err(BlueprintError::new(
                "duplicate_color",
                format!("color list contains duplicate `{color:?}`"),
            ));
        }
    }
    Ok(())
}

fn validate_unique_card_types(types: &[CardType]) -> BlueprintResult<()> {
    let mut seen = BTreeSet::new();
    for card_type in types {
        if !seen.insert(*card_type) {
            return Err(BlueprintError::new(
                "duplicate_card_type",
                format!("card type list contains duplicate `{card_type:?}`"),
            ));
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Shared blueprint metadata, errors, and invariant checkers
// ---------------------------------------------------------------------------

/// Top 6 `ge50` trigger and source-modifier families covered by this module.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintFamily {
    StepBegin,
    SourceModifierZoneObject,
    CreatureAttacks,
    PermanentEnterSelf,
    SpellCast,
    PermanentEnter,
}

impl BlueprintFamily {
    pub const fn findings_count(self) -> u32 {
        match self {
            Self::StepBegin => 282,
            Self::SourceModifierZoneObject => 207,
            Self::CreatureAttacks => 191,
            Self::PermanentEnterSelf => 172,
            Self::SpellCast => 157,
            Self::PermanentEnter => 96,
        }
    }
}

/// Event observation window aligned with `events::subscriptions::ObservationWindow`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintObservationWindow {
    BeforeDeparture,
    AfterCommit,
}

/// Disjoint stage IDs for `TriggerEvent::Subscriptions` uniqueness checks.
/// Stages `0..=3` match `artifacts::trigger::TriggerEvent::is_closed()` verbatim.
/// Stages `4..=8` reserve disjoint Wave 9 slots.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ObservationStage {
    Enter = 0,
    Departure = 1,
    Attack = 2,
    Block = 3,
    Step = 4,
    SpellCast = 5,
    BecameTarget = 6,
    EnterGraveyard = 7,
    RoomFullyUnlocked = 8,
}

/// Error returned by Wave 9 blueprint validators and invariant checkers.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct BlueprintError {
    pub code: &'static str,
    pub detail: String,
}

impl BlueprintError {
    pub fn new(code: &'static str, detail: impl Into<String>) -> Self {
        Self {
            code,
            detail: detail.into(),
        }
    }
}

impl fmt::Display for BlueprintError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "[{}] {}", self.code, self.detail)
    }
}

impl std::error::Error for BlueprintError {}

pub type BlueprintResult<T> = Result<T, BlueprintError>;

/// Invariant envelope attached to every concrete Wave 9 blueprint.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BlueprintEnvelopeMeta {
    pub schema_version: u16,
    pub family: BlueprintFamily,
    pub source_roster: SourceRoster,
    pub window: BlueprintObservationWindow,
    pub incarnation_pinned: bool,
    pub has_continuity_snapshot: bool,
    pub has_undo_token: bool,
    pub reads_private_identity: bool,
    pub has_authorized_disclosure: bool,
    pub clauses_preserved: u32,
    pub clauses_dropped: u32,
}

/// Verify state-mutation invariants: zero dropped clauses, valid schema gate,
/// and pinned incarnation identity when crossing zone boundaries.
pub fn check_state_mutation_safe(meta: &BlueprintEnvelopeMeta) -> BlueprintResult<()> {
    if meta.clauses_dropped != 0 {
        return Err(BlueprintError::new(
            "silent_clause_drop",
            format!(
                "family {:?} dropped {} clause(s); fail-closed lowering forbids clause drops",
                meta.family, meta.clauses_dropped
            ),
        ));
    }
    if meta.schema_version < 6 {
        return Err(BlueprintError::new(
            "schema_version_too_low",
            format!(
                "family {:?} requires schema_version >= 6 (got {})",
                meta.family, meta.schema_version
            ),
        ));
    }
    if meta.clauses_preserved == 0 {
        return Err(BlueprintError::new(
            "empty_clause_set",
            format!("family {:?} must preserve at least one clause", meta.family),
        ));
    }
    if !meta.incarnation_pinned {
        return Err(BlueprintError::new(
            "unpinned_incarnation",
            format!(
                "family {:?} must pin ObjectRef incarnation to prevent CR 400.7 cross-object drift",
                meta.family
            ),
        ));
    }
    Ok(())
}

/// Verify hidden-information invariants: no private card identities may be read
/// unless backed by an explicit authorized disclosure receipt.
pub fn check_hidden_info_safe(meta: &BlueprintEnvelopeMeta) -> BlueprintResult<()> {
    if meta.reads_private_identity && !meta.has_authorized_disclosure {
        return Err(BlueprintError::new(
            "hidden_info_leak",
            format!(
                "family {:?} reads private object identity without authorized disclosure",
                meta.family
            ),
        ));
    }
    Ok(())
}

/// Verify rollback invariants: every state-touching blueprint must carry both a
/// continuity snapshot (for departure/untap expiry) and a reversible undo token.
pub fn check_rollback_safe(meta: &BlueprintEnvelopeMeta) -> BlueprintResult<()> {
    if !meta.has_undo_token {
        return Err(BlueprintError::new(
            "missing_undo_token",
            format!(
                "family {:?} must bind a reversible undo token for clean transaction rollback",
                meta.family
            ),
        ));
    }
    if !meta.has_continuity_snapshot {
        return Err(BlueprintError::new(
            "missing_continuity_snapshot",
            format!(
                "family {:?} must bind a source continuity snapshot for deterministic expiry",
                meta.family
            ),
        ));
    }
    Ok(())
}

/// Run all three core runtime invariant checks on a blueprint envelope.
pub fn validate_envelope_invariants(meta: &BlueprintEnvelopeMeta) -> BlueprintResult<()> {
    check_state_mutation_safe(meta)?;
    check_hidden_info_safe(meta)?;
    check_rollback_safe(meta)
}

/// True when reading card identities from `zone` would expose hidden information.
pub const fn zone_holds_private_identities(zone: Zone) -> bool {
    matches!(zone, Zone::Hand | Zone::Library | Zone::Outside)
}

/// Check that a multi-branch subscription has disjoint `ObservationStage` slots.
pub fn check_disjoint_stages(stages: &[ObservationStage]) -> BlueprintResult<()> {
    let mut seen = BTreeSet::new();
    for stage in stages {
        if !seen.insert(*stage) {
            return Err(BlueprintError::new(
                "stage_collision",
                format!(
                    "multiple subscription branches collide on stage `{stage:?}` (violates TriggerEvent::is_closed)"
                ),
            ));
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 1. `step.begin` trigger blueprint (282 findings)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StepBeginComparisonKind {
    AtLeast,
    AtMost,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum StepBeginPlayerTarget {
    Controller { relation: PlayerRelation },
    Owner,
    /// `source_attachment_controller == $context.player`.
    AttachedPermanentController { required_type: Option<CardType> },
    /// `source_attached_player == $context.player`.
    AttachedPlayer,
}

/// Turn-history metric proposals required by `step.begin` intervening checks.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum StepBeginHistoryMetric {
    AnyCreatureDied,
    PermanentLeft {
        scope: ZoneScope,
        excluded_types: Vec<CardType>,
    },
    PlayerAttacked {
        scope: ZoneScope,
    },
    NonlandPermanentsEntered {
        scope: ZoneScope,
    },
    PermanentEntered {
        scope: ZoneScope,
        types_all: Vec<CardType>,
        types_any: Vec<CardType>,
    },
    CreatureDied {
        scope: ZoneScope,
    },
    PermanentDied {
        scope: ZoneScope,
    },
    CardDiscarded {
        scope: ZoneScope,
    },
    CardArrivedGraveyard {
        scope: ZoneScope,
        types_all: Vec<CardType>,
        types_any: Vec<CardType>,
    },
    PermanentArrivedGraveyard {
        scope: ZoneScope,
        types_all: Vec<CardType>,
        types_any: Vec<CardType>,
    },
    CardLeftGraveyard {
        scope: ZoneScope,
    },
    CardArrivedExile {
        scope: ZoneScope,
    },
    PermanentArrivedHand {
        scope: ZoneScope,
    },
    CreatureAttacked {
        scope: ZoneScope,
    },
    PlayerLostLifeMax {
        scope: ZoneScope,
    },
    SpellWarped,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum StepBeginInterveningBlueprint {
    NativeOpponentHasMoreLands,
    NativeSourceCounterAtLeast {
        counter: String,
        minimum: u32,
    },
    NativeSourceCounterAbsent {
        counter: String,
    },
    HistoryCount {
        comparison: StepBeginComparisonKind,
        metric: StepBeginHistoryMetric,
        threshold: i32,
    },
    UpkeepParticipantHandCount {
        comparison: StepBeginComparisonKind,
        threshold: i32,
    },
    ControllerHasTheInitiative,
    SourcePaidImpendingWithTimeCounter,
    SourceInZone {
        zone: Zone,
    },
    ControllerHandAdvantage {
        minimum: i32,
    },
    UniquePlayerMaximum {
        metric_key: String,
    },
    All {
        children: Vec<StepBeginInterveningBlueprint>,
    },
    Any {
        children: Vec<StepBeginInterveningBlueprint>,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StepBeginBlueprint {
    pub source: SourceRoster,
    pub step: Step,
    pub player: StepBeginPlayerTarget,
    pub limit: Option<UsageLimit>,
    pub intervening: Option<StepBeginInterveningBlueprint>,
    pub meta: BlueprintEnvelopeMeta,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct StepBeginRuntimePlan {
    pub command_roster_already_native: bool,
    pub needs_step_player_extension: bool,
    pub needs_intervening_public_wrapper: bool,
    pub intervening_nodes: usize,
    pub stage: ObservationStage,
}

fn validate_step_begin_intervening(
    node: &StepBeginInterveningBlueprint,
    depth: usize,
    reads_private_identities: bool,
) -> BlueprintResult<(usize, bool)> {
    if depth > MAX_PUBLIC_CONDITION_DEPTH {
        return Err(BlueprintError::new(
            "intervening_depth_exceeded",
            format!("step.begin intervening depth {depth} exceeds MAX_PUBLIC_CONDITION_DEPTH ({MAX_PUBLIC_CONDITION_DEPTH})"),
        ));
    }
    match node {
        StepBeginInterveningBlueprint::NativeOpponentHasMoreLands => Ok((1, false)),
        StepBeginInterveningBlueprint::NativeSourceCounterAtLeast { counter, minimum } => {
            if !is_valid_counter_name(counter) || *minimum == 0 {
                return Err(BlueprintError::new(
                    "invalid_intervening_counter",
                    "SourceCounterAtLeast requires normalized counter name and minimum >= 1",
                ));
            }
            Ok((1, false))
        }
        StepBeginInterveningBlueprint::NativeSourceCounterAbsent { counter } => {
            if !is_valid_counter_name(counter) {
                return Err(BlueprintError::new(
                    "invalid_intervening_counter",
                    "SourceCounterAbsent requires normalized counter name",
                ));
            }
            Ok((1, false))
        }
        StepBeginInterveningBlueprint::HistoryCount {
            metric, threshold, ..
        } => {
            if *threshold < 0 {
                return Err(BlueprintError::new(
                    "negative_history_threshold",
                    "step.begin HistoryCount threshold must be non-negative",
                ));
            }
            match metric {
                StepBeginHistoryMetric::PermanentLeft { excluded_types, .. } => {
                    validate_unique_card_types(excluded_types)?;
                }
                StepBeginHistoryMetric::PermanentEntered {
                    types_all,
                    types_any,
                    ..
                }
                | StepBeginHistoryMetric::CardArrivedGraveyard {
                    types_all,
                    types_any,
                    ..
                }
                | StepBeginHistoryMetric::PermanentArrivedGraveyard {
                    types_all,
                    types_any,
                    ..
                } => {
                    validate_unique_card_types(types_all)?;
                    validate_unique_card_types(types_any)?;
                }
                _ => {}
            }
            Ok((1, true))
        }
        StepBeginInterveningBlueprint::UpkeepParticipantHandCount { threshold, .. } => {
            if *threshold < 0 {
                return Err(BlueprintError::new(
                    "negative_hand_threshold",
                    "UpkeepParticipantHandCount threshold must be non-negative",
                ));
            }
            if reads_private_identities {
                return Err(BlueprintError::new(
                    "hidden_info_hand_identity",
                    "UpkeepParticipantHandCount may only read public hand size, never card identities",
                ));
            }
            Ok((1, true))
        }
        StepBeginInterveningBlueprint::ControllerHasTheInitiative
        | StepBeginInterveningBlueprint::SourcePaidImpendingWithTimeCounter => Ok((1, true)),
        StepBeginInterveningBlueprint::SourceInZone { zone } => {
            if zone_holds_private_identities(*zone) && reads_private_identities {
                return Err(BlueprintError::new(
                    "hidden_info_source_zone",
                    format!("SourceInZone({zone:?}) cannot expose private card identity"),
                ));
            }
            Ok((1, true))
        }
        StepBeginInterveningBlueprint::ControllerHandAdvantage { minimum } => {
            if *minimum < 0 {
                return Err(BlueprintError::new(
                    "negative_hand_advantage",
                    "ControllerHandAdvantage minimum must be non-negative",
                ));
            }
            Ok((1, true))
        }
        StepBeginInterveningBlueprint::UniquePlayerMaximum { metric_key } => {
            if !is_valid_normalized_token(metric_key) {
                return Err(BlueprintError::new(
                    "invalid_metric_key",
                    "UniquePlayerMaximum metric_key must be a normalized non-empty token",
                ));
            }
            Ok((1, true))
        }
        StepBeginInterveningBlueprint::All { children }
        | StepBeginInterveningBlueprint::Any { children } => {
            if children.is_empty() || children.len() > MAX_PUBLIC_CONDITION_CHILDREN {
                return Err(BlueprintError::new(
                    "invalid_combinator_arity",
                    format!(
                        "intervening combinator requires 1..={MAX_PUBLIC_CONDITION_CHILDREN} children (got {})",
                        children.len()
                    ),
                ));
            }
            let mut total = 1usize;
            let mut needs_public = false;
            for child in children {
                let (sub_count, sub_public) =
                    validate_step_begin_intervening(child, depth + 1, reads_private_identities)?;
                total += sub_count;
                needs_public |= sub_public;
            }
            Ok((total, needs_public))
        }
    }
}

/// Exhaustively validate a Wave 9 `step.begin` blueprint.
pub fn validate_step_begin_blueprint(
    bp: &StepBeginBlueprint,
) -> BlueprintResult<StepBeginRuntimePlan> {
    if bp.meta.family != BlueprintFamily::StepBegin {
        return Err(BlueprintError::new(
            "wrong_family",
            "expected BlueprintFamily::StepBegin",
        ));
    }
    validate_envelope_invariants(&bp.meta)?;
    if bp.source != bp.meta.source_roster {
        return Err(BlueprintError::new(
            "roster_mismatch",
            "step.begin source roster must match envelope metadata",
        ));
    }
    if bp.step == Step::Opening {
        return Err(BlueprintError::new(
            "invalid_step",
            "step.begin cannot target Step::Opening",
        ));
    }
    if let Some(limit) = bp.limit {
        if limit != UsageLimit::OncePerTurnLiveIncarnation {
            return Err(BlueprintError::new(
                "unsupported_limit",
                "step.begin only supports UsageLimit::OncePerTurnLiveIncarnation",
            ));
        }
    }
    if bp.source == SourceRoster::Graveyard {
        if bp.step != Step::Upkeep || bp.player != StepBeginPlayerTarget::Owner {
            return Err(BlueprintError::new(
                "invalid_graveyard_step",
                "step.begin from Graveyard requires Step::Upkeep and StepBeginPlayerTarget::Owner",
            ));
        }
        if bp.limit.is_some() {
            return Err(BlueprintError::new(
                "graveyard_step_limit_forbidden",
                "step.begin from Graveyard does not support trigger_limit",
            ));
        }
    }
    let needs_step_player_extension = matches!(
        bp.player,
        StepBeginPlayerTarget::AttachedPermanentController { .. }
            | StepBeginPlayerTarget::AttachedPlayer
    );
    let (intervening_nodes, needs_intervening_public_wrapper) = match &bp.intervening {
        Some(node) => validate_step_begin_intervening(node, 0, bp.meta.reads_private_identity)?,
        None => (0, false),
    };
    Ok(StepBeginRuntimePlan {
        command_roster_already_native: bp.source == SourceRoster::Command,
        needs_step_player_extension,
        needs_intervening_public_wrapper,
        intervening_nodes,
        stage: ObservationStage::Step,
    })
}

/// Strict JSON envelope parser for `step.begin` using local 2-arg `has_exact_keys`.
pub fn parse_step_begin_clause_envelope(value: &Value) -> LoweringResult<(Step, PlayerRelation)> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("step.begin envelope must be a JSON object"))?;
    if !has_exact_keys(map, &["step", "player_relation", "schema_version"]) {
        return Err(LoweringError::native(
            "step.begin envelope requires exact keys `step`, `player_relation`, `schema_version`",
        ));
    }
    let sv = exact_u32(&map["schema_version"], "schema_version")?;
    if sv < 6 {
        return Err(LoweringError::native(
            "step.begin blueprint envelope requires schema_version >= 6",
        ));
    }
    let step = match exact_str(&map["step"], "step")? {
        "untap" => Step::Untap,
        "upkeep" => Step::Upkeep,
        "draw" => Step::Draw,
        "precombat_main" => Step::PrecombatMain,
        "beginning_combat" => Step::BeginningCombat,
        "declare_attackers" => Step::DeclareAttackers,
        "declare_blockers" => Step::DeclareBlockers,
        "combat_damage" => Step::CombatDamage,
        "end_combat" => Step::EndCombat,
        "postcombat_main" => Step::PostcombatMain,
        "end_step" | "end" => Step::End,
        "cleanup" => Step::Cleanup,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported step.begin step `{other}`"
            )));
        }
    };
    let rel = match exact_str(&map["player_relation"], "player_relation")? {
        "any" => PlayerRelation::Any,
        "controller" => PlayerRelation::Controller,
        "opponent" => PlayerRelation::Opponent,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported step.begin player_relation `{other}`"
            )));
        }
    };
    Ok((step, rel))
}

// ---------------------------------------------------------------------------
// 2. `source modifier $source.zone_object` blueprint (207 findings)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintModifierDuration {
    UntilEndOfTurn,
    /// Reuses continuity semantics of `layers::Duration::UntilSourceLeavesOrUntaps`.
    WhileSourceRemainsTapped,
    /// Reuses turn-boundary semantics of `layers::Duration::UntilNextTurn`.
    UntilControllerNextTurn,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum BlueprintMaxTargets {
    Fixed { count: u32 },
    SelectedTargetCount,
    CastXEffectAmount { coefficient: i32 },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ModifierTargetMode {
    SourceZoneObject,
    BoundAttacker,
    SingleTarget,
    MultiTargets {
        maximum_targets: BlueprintMaxTargets,
        announced_target_count: bool,
    },
    BattlefieldPredicate {
        nonempty_filter: bool,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum BlueprintModifierPayload {
    StatsAndKeywords {
        power: i32,
        toughness: i32,
        keywords: Vec<Keyword>,
        dynamic_history_fact: Option<String>,
    },
    SetColors {
        colors: Vec<ManaColor>,
    },
    SwitchPowerToughness,
    Animate {
        base_power: i32,
        base_toughness: i32,
        card_types: Vec<CardType>,
        colors: Option<Vec<ManaColor>>,
        retain_types: bool,
        remove_all_abilities: bool,
        keywords: Vec<Keyword>,
    },
    TapRider {
        target_is_source: bool,
        tapped: bool,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceModifierBlueprint {
    pub source_ref: ObjectRef,
    pub active_zone: Zone,
    pub target_mode: ModifierTargetMode,
    pub duration: BlueprintModifierDuration,
    pub payload: BlueprintModifierPayload,
    pub meta: BlueprintEnvelopeMeta,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SourceModifierRuntimePlan {
    pub native_operation_ready: bool,
    pub reuses_existing_duration_continuity: bool,
    pub requires_layer_snapshot_undo: bool,
    pub requires_target_count_announcement: bool,
}

/// Exhaustively validate a Wave 9 source-modifier / multi-target blueprint.
pub fn validate_source_modifier_blueprint(
    bp: &SourceModifierBlueprint,
) -> BlueprintResult<SourceModifierRuntimePlan> {
    if bp.meta.family != BlueprintFamily::SourceModifierZoneObject {
        return Err(BlueprintError::new(
            "wrong_family",
            "expected BlueprintFamily::SourceModifierZoneObject",
        ));
    }
    validate_envelope_invariants(&bp.meta)?;
    if bp.active_zone != Zone::Battlefield {
        return Err(BlueprintError::new(
            "invalid_modifier_zone",
            "source modifier requires active_zone == Zone::Battlefield",
        ));
    }
    let mut requires_target_count_announcement = false;
    match bp.target_mode {
        ModifierTargetMode::MultiTargets {
            maximum_targets,
            announced_target_count,
        } => {
            requires_target_count_announcement = announced_target_count;
            match maximum_targets {
                BlueprintMaxTargets::Fixed { count } if count == 0 => {
                    return Err(BlueprintError::new(
                        "zero_max_targets",
                        "MultiTargets Fixed maximum_targets must be positive",
                    ));
                }
                BlueprintMaxTargets::CastXEffectAmount { coefficient } if coefficient <= 0 => {
                    return Err(BlueprintError::new(
                        "nonpositive_x_coefficient",
                        "CastXEffectAmount coefficient must be positive",
                    ));
                }
                _ => {}
            }
        }
        ModifierTargetMode::BattlefieldPredicate { nonempty_filter } if !nonempty_filter => {
            return Err(BlueprintError::new(
                "unbounded_predicate_modifier",
                "BattlefieldPredicate modifier must carry a non-empty predicate filter",
            ));
        }
        _ => {}
    }

    match &bp.payload {
        BlueprintModifierPayload::StatsAndKeywords {
            power,
            toughness,
            keywords,
            dynamic_history_fact,
        } => {
            validate_unique_keywords(keywords)?;
            if let Some(fact) = dynamic_history_fact {
                if !is_valid_normalized_token(fact) {
                    return Err(BlueprintError::new(
                        "invalid_dynamic_fact",
                        "dynamic_history_fact must be a normalized non-empty token",
                    ));
                }
            } else if *power == 0 && *toughness == 0 && keywords.is_empty() {
                return Err(BlueprintError::new(
                    "empty_modifier",
                    "fixed StatsAndKeywords modifier must change stats or grant keywords",
                ));
            }
        }
        BlueprintModifierPayload::SetColors { colors } => {
            if colors.is_empty() {
                return Err(BlueprintError::new(
                    "empty_color_set",
                    "SetColors modifier requires at least one mana color",
                ));
            }
            validate_unique_colors(colors, true)?;
        }
        BlueprintModifierPayload::SwitchPowerToughness => {
            if !matches!(
                bp.target_mode,
                ModifierTargetMode::MultiTargets { .. } | ModifierTargetMode::SingleTarget
            ) {
                return Err(BlueprintError::new(
                    "invalid_switch_target",
                    "SwitchPowerToughness requires SingleTarget or MultiTargets",
                ));
            }
        }
        BlueprintModifierPayload::Animate {
            card_types,
            colors,
            keywords,
            ..
        } => {
            if card_types.is_empty() {
                return Err(BlueprintError::new(
                    "empty_card_types",
                    "Animate modifier requires at least one CardType",
                ));
            }
            validate_unique_card_types(card_types)?;
            if let Some(cols) = colors {
                if cols.is_empty() {
                    return Err(BlueprintError::new(
                        "empty_animate_colors",
                        "Animate modifier colors when present must be non-empty",
                    ));
                }
                validate_unique_colors(cols, true)?;
            }
            validate_unique_keywords(keywords)?;
        }
        BlueprintModifierPayload::TapRider { tapped, .. } => {
            if !*tapped {
                return Err(BlueprintError::new(
                    "invalid_tap_rider",
                    "TapRider requires tapped == true",
                ));
            }
            if bp.duration != BlueprintModifierDuration::WhileSourceRemainsTapped {
                return Err(BlueprintError::new(
                    "tap_rider_duration_mismatch",
                    "TapRider requires BlueprintModifierDuration::WhileSourceRemainsTapped",
                ));
            }
        }
    }

    let native_operation_ready = matches!(
        bp.target_mode,
        ModifierTargetMode::SourceZoneObject
            | ModifierTargetMode::BoundAttacker
            | ModifierTargetMode::SingleTarget
    ) && bp.duration == BlueprintModifierDuration::UntilEndOfTurn
        && matches!(
            &bp.payload,
            BlueprintModifierPayload::StatsAndKeywords {
                dynamic_history_fact: None,
                ..
            }
        );

    let reuses_existing_duration_continuity = matches!(
        bp.duration,
        BlueprintModifierDuration::WhileSourceRemainsTapped
            | BlueprintModifierDuration::UntilControllerNextTurn
    );

    Ok(SourceModifierRuntimePlan {
        native_operation_ready,
        reuses_existing_duration_continuity,
        requires_layer_snapshot_undo: true,
        requires_target_count_announcement,
    })
}

/// Strict JSON envelope parser for a fixed `$source.zone_object` modifier.
pub fn parse_source_modifier_envelope(value: &Value) -> LoweringResult<(i32, i32, bool)> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("source modifier envelope must be a JSON object"))?;
    if !has_exact_keys(
        map,
        &[
            "card",
            "power",
            "toughness",
            "while_source_remains_tapped",
        ],
    ) {
        return Err(LoweringError::native(
            "source modifier envelope requires exact keys `card`, `power`, `toughness`, `while_source_remains_tapped`",
        ));
    }
    let card = exact_str(&map["card"], "card")?;
    if card != "$source.zone_object" && card != "$targets" {
        return Err(LoweringError::native(format!(
            "unsupported source modifier card target `{card}`"
        )));
    }
    let power = exact_i32(&map["power"], "power")?;
    let toughness = exact_i32(&map["toughness"], "toughness")?;
    let while_tapped = exact_bool(
        &map["while_source_remains_tapped"],
        "while_source_remains_tapped",
    )?;
    Ok((power, toughness, while_tapped))
}

// ---------------------------------------------------------------------------
// 3. `creature.attacks` trigger blueprint (191 findings)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackBatchGroupingKind {
    Declaration,
    Player,
    PlayerOrPlaneswalker,
    OpponentOrTheirPlaneswalker,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackCountSubjectKind {
    SelfAttacker,
    Controlled,
    Opponent,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AloneSubjectKind {
    Source,
    Controlled,
    QualifiedControlled { has_filter: bool },
    Attached,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum AttackBlueprintShape {
    QualifiedAttackBatch {
        grouping: AttackBatchGroupingKind,
        exact_count: bool,
        threshold: u32,
        exclude_source: bool,
        has_extra_intervening: bool,
    },
    SourceAttackingSaddled,
    DefendingRecipient {
        source_only: bool,
        defending_is_source_controller: Option<bool>,
        types_any: Vec<CardType>,
        min_power: Option<i32>,
        min_total_counters: Option<u32>,
    },
    MinAttackers {
        subject: AttackCountSubjectKind,
        minimum: u32,
        first_combat_phase_this_turn: bool,
    },
    SourceWithMinTotalPower {
        minimum: u32,
    },
    AttackingAlone {
        subject: AloneSubjectKind,
    },
    SourceAttackingOpponentWithMostLife,
    SourceAttackingMostLife {
        first_declared_attack_this_turn: bool,
    },
    SourceOrAttachedCreature,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureAttacksBlueprint {
    pub source: SourceRoster,
    pub shape: AttackBlueprintShape,
    pub uses_committed_declaration_snapshot: bool,
    /// Must remain `false` for `SourceAttackingOpponentWithMostLife` so it never aliases
    /// `AttackSubject::SourceAttackingMostLife` (which checks ALL `state.live_seats()`).
    pub aliases_all_seats_most_life: bool,
    /// Must remain `false` for `SourceOrAttachedCreature` so it never packs two
    /// `Timing::Attack` subscriptions onto stage `2`.
    pub packed_into_two_attack_subscriptions: bool,
    pub meta: BlueprintEnvelopeMeta,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CreatureAttacksRuntimePlan {
    pub lossless_existing_subject: bool,
    pub requires_new_attack_subject: bool,
    pub stage: ObservationStage,
}

/// Exhaustively validate a Wave 9 `creature.attacks` blueprint.
pub fn validate_creature_attacks_blueprint(
    bp: &CreatureAttacksBlueprint,
) -> BlueprintResult<CreatureAttacksRuntimePlan> {
    if bp.meta.family != BlueprintFamily::CreatureAttacks {
        return Err(BlueprintError::new(
            "wrong_family",
            "expected BlueprintFamily::CreatureAttacks",
        ));
    }
    validate_envelope_invariants(&bp.meta)?;
    if bp.source != bp.meta.source_roster {
        return Err(BlueprintError::new(
            "roster_mismatch",
            "creature.attacks source roster must match envelope metadata",
        ));
    }
    if !bp.uses_committed_declaration_snapshot {
        return Err(BlueprintError::new(
            "missing_declaration_snapshot",
            "creature.attacks triggers must evaluate against the committed declaration event",
        ));
    }
    if bp.source == SourceRoster::Command {
        return Err(BlueprintError::new(
            "invalid_attack_roster",
            "creature.attacks blueprint only admits Battlefield or Graveyard rosters",
        ));
    }

    let lossless_existing_subject = match &bp.shape {
        AttackBlueprintShape::QualifiedAttackBatch {
            threshold,
            has_extra_intervening,
            ..
        } => {
            if *threshold == 0 {
                return Err(BlueprintError::new(
                    "zero_batch_threshold",
                    "QualifiedAttackBatch threshold must be positive",
                ));
            }
            if bp.source == SourceRoster::Graveyard && !*has_extra_intervening {
                return Err(BlueprintError::new(
                    "graveyard_batch_missing_intervening",
                    "graveyard QualifiedAttackBatch requires an explicit intervening condition",
                ));
            }
            false
        }
        AttackBlueprintShape::SourceAttackingSaddled => false,
        AttackBlueprintShape::DefendingRecipient { types_any, .. } => {
            validate_unique_card_types(types_any)?;
            false
        }
        AttackBlueprintShape::MinAttackers {
            subject,
            minimum,
            first_combat_phase_this_turn,
        } => {
            if *minimum == 0 {
                return Err(BlueprintError::new(
                    "zero_attacker_minimum",
                    "MinAttackers minimum must be positive",
                ));
            }
            if bp.source == SourceRoster::Graveyard
                && *subject != AttackCountSubjectKind::Controlled
            {
                return Err(BlueprintError::new(
                    "invalid_graveyard_attack_subject",
                    "graveyard MinAttackers only admits AttackCountSubjectKind::Controlled",
                ));
            }
            bp.source == SourceRoster::Battlefield
                && *subject == AttackCountSubjectKind::SelfAttacker
                && !*first_combat_phase_this_turn
        }
        AttackBlueprintShape::SourceWithMinTotalPower { minimum } => {
            if *minimum == 0 {
                return Err(BlueprintError::new(
                    "zero_total_power_minimum",
                    "SourceWithMinTotalPower minimum must be positive",
                ));
            }
            false
        }
        AttackBlueprintShape::AttackingAlone { subject } => match subject {
            AloneSubjectKind::Controlled => bp.source == SourceRoster::Battlefield,
            AloneSubjectKind::QualifiedControlled { has_filter } => {
                if !*has_filter {
                    return Err(BlueprintError::new(
                        "empty_qualified_alone_filter",
                        "QualifiedControlled requires a non-empty attacker filter",
                    ));
                }
                false
            }
            AloneSubjectKind::Source | AloneSubjectKind::Attached => false,
        },
        AttackBlueprintShape::SourceAttackingOpponentWithMostLife => {
            if bp.aliases_all_seats_most_life {
                return Err(BlueprintError::new(
                    "most_life_semantics_mismatch",
                    "SourceAttackingOpponentWithMostLife must NOT alias AttackSubject::SourceAttackingMostLife",
                ));
            }
            false
        }
        AttackBlueprintShape::SourceAttackingMostLife {
            first_declared_attack_this_turn,
        } => bp.source == SourceRoster::Battlefield && !*first_declared_attack_this_turn,
        AttackBlueprintShape::SourceOrAttachedCreature => {
            if bp.packed_into_two_attack_subscriptions {
                return Err(BlueprintError::new(
                    "attack_stage_collision",
                    "SourceOrAttachedCreature must NOT pack two Timing::Attack subscriptions onto stage 2",
                ));
            }
            false
        }
    };

    Ok(CreatureAttacksRuntimePlan {
        lossless_existing_subject,
        requires_new_attack_subject: !lossless_existing_subject,
        stage: ObservationStage::Attack,
    })
}

// ---------------------------------------------------------------------------
// 4. `permanent.enter.self` trigger blueprint (172 findings)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EnterSelfGreaterMetric {
    LandCount,
    Life,
    CreatureCount,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum EnterSelfFact {
    ControllerAttackedThisTurn,
    ControllerPermanentLeftThisTurn,
    AnyCreatureDiedThisTurn,
    OpponentLostLifeThisTurn,
    OpponentHasGreaterMetric { metric: EnterSelfGreaterMetric },
    ControllerBelowStartingLife,
    ControllerLifeGainedThisTurn,
    ControllerGraveyardDistinctCardTypes,
    ControllerLargestCreatureTypeGroup,
    ControllerHasNotCompletedTombDungeon,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EnterSelfZoneCountClause {
    pub zone: Zone,
    pub scope: ZoneScope,
    pub minimum: i32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum EnterSelfBlueprintQualifier {
    PublicFactAtLeast {
        fact: EnterSelfFact,
        amount: u32,
    },
    EnteredFromZone {
        zone: Zone,
    },
    GraveyardCountAtLeast {
        scope: ZoneScope,
        minimum: i32,
    },
    AnyZoneCountAtLeast {
        terms: Vec<EnterSelfZoneCountClause>,
    },
    TributeUnpaid,
    RavenousXAtLeast {
        minimum_x: u32,
    },
    DeclaredCastCostPaid {
        instances: Vec<String>,
    },
    GiftCostPaid,
    VariableKickerPaid,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PermanentEnterSelfBlueprint {
    pub active_zone: Zone,
    pub qualifier: EnterSelfBlueprintQualifier,
    pub intervening: bool,
    pub has_targets: bool,
    pub meta: BlueprintEnvelopeMeta,
}

/// Exhaustively validate a Wave 9 `permanent.enter.self` blueprint.
pub fn validate_permanent_enter_self_blueprint(
    bp: &PermanentEnterSelfBlueprint,
) -> BlueprintResult<ObservationStage> {
    if bp.meta.family != BlueprintFamily::PermanentEnterSelf {
        return Err(BlueprintError::new(
            "wrong_family",
            "expected BlueprintFamily::PermanentEnterSelf",
        ));
    }
    validate_envelope_invariants(&bp.meta)?;
    if bp.active_zone != Zone::Battlefield {
        return Err(BlueprintError::new(
            "invalid_enter_self_zone",
            "permanent.enter.self requires active_zone == Zone::Battlefield",
        ));
    }
    if bp.meta.window != BlueprintObservationWindow::AfterCommit {
        return Err(BlueprintError::new(
            "invalid_observation_window",
            "permanent.enter.self must observe BlueprintObservationWindow::AfterCommit",
        ));
    }
    match &bp.qualifier {
        EnterSelfBlueprintQualifier::PublicFactAtLeast { amount, .. } => {
            if *amount == 0 {
                return Err(BlueprintError::new(
                    "zero_fact_amount",
                    "PublicFactAtLeast amount must be at least 1",
                ));
            }
        }
        EnterSelfBlueprintQualifier::EnteredFromZone { zone } => {
            if zone_holds_private_identities(*zone) && bp.meta.reads_private_identity {
                return Err(BlueprintError::new(
                    "hidden_info_origin_identity",
                    format!(
                        "EnteredFromZone({zone:?}) may not expose unrevealed private card identity"
                    ),
                ));
            }
        }
        EnterSelfBlueprintQualifier::GraveyardCountAtLeast { minimum, .. } => {
            if *minimum < 0 {
                return Err(BlueprintError::new(
                    "negative_graveyard_count",
                    "GraveyardCountAtLeast minimum must be non-negative",
                ));
            }
        }
        EnterSelfBlueprintQualifier::AnyZoneCountAtLeast { terms } => {
            if terms.is_empty() || terms.len() > MAX_PUBLIC_CONDITION_CHILDREN {
                return Err(BlueprintError::new(
                    "invalid_zone_count_arity",
                    format!(
                        "AnyZoneCountAtLeast requires 1..={MAX_PUBLIC_CONDITION_CHILDREN} terms (got {})",
                        terms.len()
                    ),
                ));
            }
            for term in terms {
                if term.minimum < 0 {
                    return Err(BlueprintError::new(
                        "negative_zone_count_minimum",
                        "AnyZoneCountAtLeast term minimum must be non-negative",
                    ));
                }
                if zone_holds_private_identities(term.zone) && bp.meta.reads_private_identity {
                    return Err(BlueprintError::new(
                        "hidden_info_zone_term",
                        format!(
                            "AnyZoneCountAtLeast term on {:?} may only read public count, not identity",
                            term.zone
                        ),
                    ));
                }
            }
        }
        EnterSelfBlueprintQualifier::RavenousXAtLeast { minimum_x } => {
            if *minimum_x != 5 {
                return Err(BlueprintError::new(
                    "invalid_ravenous_threshold",
                    "CR 702.156a Ravenous threshold must be exactly 5",
                ));
            }
        }
        EnterSelfBlueprintQualifier::DeclaredCastCostPaid { instances } => {
            if instances.is_empty() {
                return Err(BlueprintError::new(
                    "empty_cost_instances",
                    "DeclaredCastCostPaid requires at least one cost instance",
                ));
            }
            let mut seen = BTreeSet::new();
            for item in instances {
                if !is_valid_bargain_cost_instance(item) {
                    return Err(BlueprintError::new(
                        "invalid_bargain_instance",
                        format!("invalid bargain cost instance `{item}`"),
                    ));
                }
                if !seen.insert(item.as_str()) {
                    return Err(BlueprintError::new(
                        "duplicate_cost_instance",
                        format!("duplicate bargain cost instance `{item}`"),
                    ));
                }
            }
        }
        EnterSelfBlueprintQualifier::TributeUnpaid
        | EnterSelfBlueprintQualifier::GiftCostPaid
        | EnterSelfBlueprintQualifier::VariableKickerPaid => {}
    }
    Ok(ObservationStage::Enter)
}

// ---------------------------------------------------------------------------
// 5. `spell.cast` trigger blueprint (157 findings)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SpellCasterScope {
    Any,
    Controller,
    Opponent,
    SourceOwner,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum SpellOriginRule {
    Eq { zone: Zone },
    Ne { zone: Zone },
    NotFromHandOrNotOwnedByController,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ChosenAnnotationKind {
    ChosenColor,
    ChosenCreatureType,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpellCastBlueprint {
    pub active_zone: Zone,
    pub subject_is_source: bool,
    pub caster: SpellCasterScope,
    pub off_turn: Option<bool>,
    pub origin: Option<SpellOriginRule>,
    pub creature_target_controllers_min: Option<u32>,
    pub qualified_ordinal: Option<u32>,
    pub qualified_ordinal_negated: bool,
    pub qualified_minimum_colors: Option<u8>,
    pub caster_spell_number: Option<u32>,
    pub chosen_annotation: Option<ChosenAnnotationKind>,
    pub kicked: Option<bool>,
    pub has_x_cost: Option<bool>,
    pub x_cost_spell_number: Option<u32>,
    pub source_tapped_required: Option<bool>,
    pub meta: BlueprintEnvelopeMeta,
}

impl SpellCastBlueprint {
    pub fn has_qualifier(&self) -> bool {
        self.origin.is_some()
            || self.creature_target_controllers_min.is_some()
            || self.qualified_ordinal.is_some()
            || self.chosen_annotation.is_some()
            || self.kicked.is_some()
            || self.has_x_cost.is_some()
            || self.x_cost_spell_number.is_some()
            || self.off_turn.is_some()
    }
}

/// Exhaustively validate a Wave 9 `spell.cast` blueprint.
pub fn validate_spell_cast_blueprint(bp: &SpellCastBlueprint) -> BlueprintResult<ObservationStage> {
    if bp.meta.family != BlueprintFamily::SpellCast {
        return Err(BlueprintError::new(
            "wrong_family",
            "expected BlueprintFamily::SpellCast",
        ));
    }
    validate_envelope_invariants(&bp.meta)?;
    if bp.active_zone != Zone::Battlefield {
        return Err(BlueprintError::new(
            "invalid_spell_cast_zone",
            "spell.cast blueprint requires active_zone == Zone::Battlefield",
        ));
    }
    if !bp.has_qualifier() {
        return Err(BlueprintError::new(
            "missing_spell_cast_qualifier",
            "Wave 9 spell.cast blueprint requires at least one Batch 2C qualifier",
        ));
    }
    if let Some(min) = bp.creature_target_controllers_min {
        if min == 0 {
            return Err(BlueprintError::new(
                "zero_target_controller_min",
                "creature_target_controllers_min must be >= 1",
            ));
        }
    }
    if let Some(ordinal) = bp.qualified_ordinal {
        if ordinal == 0 {
            return Err(BlueprintError::new(
                "zero_qualified_ordinal",
                "qualified_ordinal must be >= 1",
            ));
        }
    } else if bp.qualified_ordinal_negated || bp.qualified_minimum_colors.is_some() {
        return Err(BlueprintError::new(
            "dangling_ordinal_modifier",
            "qualified_ordinal_negated / minimum_colors require qualified_ordinal",
        ));
    }
    if let Some(colors) = bp.qualified_minimum_colors {
        if !(1..=5).contains(&colors) {
            return Err(BlueprintError::new(
                "invalid_minimum_colors",
                "qualified_minimum_colors must be in 1..=5",
            ));
        }
    }
    if let Some(num) = bp.caster_spell_number {
        if num == 0 {
            return Err(BlueprintError::new(
                "zero_caster_spell_number",
                "caster_spell_number must be >= 1",
            ));
        }
    }
    if let Some(num) = bp.x_cost_spell_number {
        if num == 0 {
            return Err(BlueprintError::new(
                "zero_x_spell_number",
                "x_cost_spell_number must be >= 1",
            ));
        }
        if bp.has_x_cost == Some(false) {
            return Err(BlueprintError::new(
                "contradictory_x_cost_flag",
                "x_cost_spell_number cannot be combined with has_x_cost == false",
            ));
        }
    }
    if bp.meta.reads_private_identity && !bp.meta.has_authorized_disclosure {
        return Err(BlueprintError::new(
            "hidden_info_spell_cast",
            "spell.cast origin checks may only observe the cast spell's public stack origin",
        ));
    }
    Ok(ObservationStage::SpellCast)
}

// ---------------------------------------------------------------------------
// 6. `permanent.enter` single- & multi-event blueprint (96 findings)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PermanentEnterBranchBlueprint {
    Enter {
        subject_is_source: bool,
        subject_exclude_source: bool,
        token: Option<bool>,
        entering_face_down: bool,
        reads_face_up_characteristics: bool,
        chosen_creature_type: bool,
        mana_value_at_most: Option<u32>,
    },
    Departure,
    Attack,
    Block,
    Step,
    SpellCast,
    BecameTarget {
        stack_controller: PlayerRelation,
        has_subject_filter: bool,
    },
    EnterGraveyard {
        identity_pinned: bool,
        owner_matches_source: bool,
        conflated_with_put_into_graveyard: bool,
    },
    RoomFullyUnlocked {
        actor: PlayerRelation,
    },
}

impl PermanentEnterBranchBlueprint {
    pub const fn stage(&self) -> ObservationStage {
        match self {
            Self::Enter { .. } => ObservationStage::Enter,
            Self::Departure => ObservationStage::Departure,
            Self::Attack => ObservationStage::Attack,
            Self::Block => ObservationStage::Block,
            Self::Step => ObservationStage::Step,
            Self::SpellCast => ObservationStage::SpellCast,
            Self::BecameTarget { .. } => ObservationStage::BecameTarget,
            Self::EnterGraveyard { .. } => ObservationStage::EnterGraveyard,
            Self::RoomFullyUnlocked { .. } => ObservationStage::RoomFullyUnlocked,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PermanentEnterBlueprint {
    pub source: SourceRoster,
    pub cardinality: Cardinality,
    pub limit: Option<UsageLimit>,
    pub branches: Vec<PermanentEnterBranchBlueprint>,
    pub meta: BlueprintEnvelopeMeta,
}

/// Exhaustively validate a Wave 9 `permanent.enter` single- or multi-event blueprint.
pub fn validate_permanent_enter_blueprint(
    bp: &PermanentEnterBlueprint,
) -> BlueprintResult<Vec<ObservationStage>> {
    if bp.meta.family != BlueprintFamily::PermanentEnter {
        return Err(BlueprintError::new(
            "wrong_family",
            "expected BlueprintFamily::PermanentEnter",
        ));
    }
    validate_envelope_invariants(&bp.meta)?;
    if bp.source != bp.meta.source_roster {
        return Err(BlueprintError::new(
            "roster_mismatch",
            "permanent.enter source roster must match envelope metadata",
        ));
    }
    if bp.branches.is_empty() {
        return Err(BlueprintError::new(
            "empty_branches",
            "permanent.enter blueprint requires at least one branch",
        ));
    }
    if bp.branches.len() >= 2 {
        if bp.cardinality != Cardinality::EachMember {
            return Err(BlueprintError::new(
                "multi_event_cardinality",
                "multi-event permanent.enter requires Cardinality::EachMember",
            ));
        }
        if bp.limit.is_some() {
            return Err(BlueprintError::new(
                "multi_event_limit_forbidden",
                "multi-event permanent.enter cannot carry a trigger limit in TriggerEvent::Subscriptions",
            ));
        }
    }

    let mut stages = Vec::with_capacity(bp.branches.len());
    for branch in &bp.branches {
        match branch {
            PermanentEnterBranchBlueprint::Enter {
                subject_is_source,
                subject_exclude_source,
                entering_face_down,
                reads_face_up_characteristics,
                ..
            } => {
                if *subject_is_source && *subject_exclude_source {
                    return Err(BlueprintError::new(
                        "contradictory_enter_subject",
                        "Enter branch cannot be both source and exclude_source",
                    ));
                }
                if *entering_face_down && *reads_face_up_characteristics {
                    return Err(BlueprintError::new(
                        "hidden_info_face_down_entry",
                        "CR 708.2: entering_face_down trigger must not read face-up characteristics",
                    ));
                }
            }
            PermanentEnterBranchBlueprint::BecameTarget {
                has_subject_filter, ..
            } => {
                if !*has_subject_filter {
                    return Err(BlueprintError::new(
                        "missing_became_target_subject",
                        "BecameTarget branch requires an explicit subject filter",
                    ));
                }
            }
            PermanentEnterBranchBlueprint::EnterGraveyard {
                identity_pinned,
                owner_matches_source,
                conflated_with_put_into_graveyard,
            } => {
                if !*identity_pinned || !*owner_matches_source {
                    return Err(BlueprintError::new(
                        "unpinned_enter_graveyard",
                        "EnterGraveyard requires identity_pinned and owner_matches_source",
                    ));
                }
                if *conflated_with_put_into_graveyard {
                    return Err(BlueprintError::new(
                        "put_into_graveyard_window_mismatch",
                        "EnterGraveyard (AfterCommit) must NOT conflate with ZoneTiming::PutIntoGraveyard (BeforeDeparture)",
                    ));
                }
            }
            PermanentEnterBranchBlueprint::Departure
            | PermanentEnterBranchBlueprint::Attack
            | PermanentEnterBranchBlueprint::Block
            | PermanentEnterBranchBlueprint::Step
            | PermanentEnterBranchBlueprint::SpellCast
            | PermanentEnterBranchBlueprint::RoomFullyUnlocked { .. } => {}
        }
        stages.push(branch.stage());
    }
    check_disjoint_stages(&stages)?;
    Ok(stages)
}

// ---------------------------------------------------------------------------
// Focused unit tests (8 total)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;
    use serde_json::json;

    fn sample_meta(
        family: BlueprintFamily,
        source_roster: SourceRoster,
        window: BlueprintObservationWindow,
    ) -> BlueprintEnvelopeMeta {
        BlueprintEnvelopeMeta {
            schema_version: 6,
            family,
            source_roster,
            window,
            incarnation_pinned: true,
            has_continuity_snapshot: true,
            has_undo_token: true,
            reads_private_identity: false,
            has_authorized_disclosure: false,
            clauses_preserved: 2,
            clauses_dropped: 0,
        }
    }

    #[test]
    fn step_begin_blueprint_validates_reconciled_command_and_rejects_graveyard_limit() {
        let command_bp = StepBeginBlueprint {
            source: SourceRoster::Command,
            step: Step::Upkeep,
            player: StepBeginPlayerTarget::AttachedPermanentController {
                required_type: Some(CardType::Creature),
            },
            limit: None,
            intervening: Some(StepBeginInterveningBlueprint::HistoryCount {
                comparison: StepBeginComparisonKind::AtLeast,
                metric: StepBeginHistoryMetric::AnyCreatureDied,
                threshold: 1,
            }),
            meta: sample_meta(
                BlueprintFamily::StepBegin,
                SourceRoster::Command,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        let plan = validate_step_begin_blueprint(&command_bp).expect("command step.begin valid");
        assert!(plan.command_roster_already_native);
        assert!(plan.needs_step_player_extension);
        assert!(plan.needs_intervening_public_wrapper);
        assert_eq!(plan.stage, ObservationStage::Step);

        let bad_gy = StepBeginBlueprint {
            source: SourceRoster::Graveyard,
            step: Step::Upkeep,
            player: StepBeginPlayerTarget::Owner,
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening: None,
            meta: sample_meta(
                BlueprintFamily::StepBegin,
                SourceRoster::Graveyard,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        let err = validate_step_begin_blueprint(&bad_gy).unwrap_err();
        assert_eq!(err.code, "graveyard_step_limit_forbidden");
    }

    #[test]
    fn step_begin_blueprint_parses_strict_envelope_and_checks_hidden_info_depth() {
        let parsed = parse_step_begin_clause_envelope(&json!({
            "step": "end_step",
            "player_relation": "opponent",
            "schema_version": 6
        }))
        .expect("valid step.begin envelope");
        assert_eq!(parsed, (Step::End, PlayerRelation::Opponent));
        assert!(parse_step_begin_clause_envelope(&json!({
            "step": "end_step",
            "player_relation": "opponent",
            "schema_version": 6,
            "extra": true
        }))
        .is_err());

        let mut meta = sample_meta(
            BlueprintFamily::StepBegin,
            SourceRoster::Battlefield,
            BlueprintObservationWindow::AfterCommit,
        );
        meta.reads_private_identity = true;
        meta.has_authorized_disclosure = true;
        let bad_hand = StepBeginBlueprint {
            source: SourceRoster::Battlefield,
            step: Step::Upkeep,
            player: StepBeginPlayerTarget::Controller {
                relation: PlayerRelation::Any,
            },
            limit: None,
            intervening: Some(StepBeginInterveningBlueprint::UpkeepParticipantHandCount {
                comparison: StepBeginComparisonKind::AtMost,
                threshold: 2,
            }),
            meta,
        };
        assert_eq!(
            validate_step_begin_blueprint(&bad_hand).unwrap_err().code,
            "hidden_info_hand_identity"
        );
    }

    #[test]
    fn source_modifier_blueprint_enforces_continuity_undo_and_nonempty_delta() {
        let (power, toughness, while_tapped) = parse_source_modifier_envelope(&json!({
            "card": "$source.zone_object",
            "power": 2,
            "toughness": 1,
            "while_source_remains_tapped": false
        }))
        .expect("valid source modifier envelope");
        assert_eq!((power, toughness, while_tapped), (2, 1, false));

        let empty_bp = SourceModifierBlueprint {
            source_ref: ObjectRef {
                id: ObjectId(7),
                incarnation: 1,
            },
            active_zone: Zone::Battlefield,
            target_mode: ModifierTargetMode::SourceZoneObject,
            duration: BlueprintModifierDuration::UntilEndOfTurn,
            payload: BlueprintModifierPayload::StatsAndKeywords {
                power: 0,
                toughness: 0,
                keywords: vec![],
                dynamic_history_fact: None,
            },
            meta: sample_meta(
                BlueprintFamily::SourceModifierZoneObject,
                SourceRoster::Battlefield,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        assert_eq!(
            validate_source_modifier_blueprint(&empty_bp)
                .unwrap_err()
                .code,
            "empty_modifier"
        );

        let mut no_undo = empty_bp;
        no_undo.meta.has_undo_token = false;
        assert_eq!(
            validate_source_modifier_blueprint(&no_undo)
                .unwrap_err()
                .code,
            "missing_undo_token"
        );
    }

    #[test]
    fn source_modifier_blueprint_validates_multi_target_colors_and_animate() {
        let colors_bp = SourceModifierBlueprint {
            source_ref: ObjectRef {
                id: ObjectId(12),
                incarnation: 2,
            },
            active_zone: Zone::Battlefield,
            target_mode: ModifierTargetMode::MultiTargets {
                maximum_targets: BlueprintMaxTargets::SelectedTargetCount,
                announced_target_count: true,
            },
            duration: BlueprintModifierDuration::UntilEndOfTurn,
            payload: BlueprintModifierPayload::SetColors {
                colors: vec![ManaColor::White, ManaColor::Blue],
            },
            meta: sample_meta(
                BlueprintFamily::SourceModifierZoneObject,
                SourceRoster::Battlefield,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        let plan = validate_source_modifier_blueprint(&colors_bp).expect("valid set_colors");
        assert!(!plan.native_operation_ready);
        assert!(plan.requires_target_count_announcement);

        let bad_animate = SourceModifierBlueprint {
            source_ref: ObjectRef {
                id: ObjectId(13),
                incarnation: 1,
            },
            active_zone: Zone::Battlefield,
            target_mode: ModifierTargetMode::SingleTarget,
            duration: BlueprintModifierDuration::WhileSourceRemainsTapped,
            payload: BlueprintModifierPayload::Animate {
                base_power: 4,
                base_toughness: 4,
                card_types: vec![CardType::Artifact, CardType::Creature],
                colors: Some(vec![ManaColor::Colorless]),
                retain_types: true,
                remove_all_abilities: false,
                keywords: vec![Keyword::Flying, Keyword::Haste],
            },
            meta: sample_meta(
                BlueprintFamily::SourceModifierZoneObject,
                SourceRoster::Battlefield,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        assert_eq!(
            validate_source_modifier_blueprint(&bad_animate)
                .unwrap_err()
                .code,
            "colorless_not_allowed"
        );
    }

    #[test]
    fn creature_attacks_blueprint_guards_opponent_most_life_and_stage_collision() {
        let aliased = CreatureAttacksBlueprint {
            source: SourceRoster::Battlefield,
            shape: AttackBlueprintShape::SourceAttackingOpponentWithMostLife,
            uses_committed_declaration_snapshot: true,
            aliases_all_seats_most_life: true,
            packed_into_two_attack_subscriptions: false,
            meta: sample_meta(
                BlueprintFamily::CreatureAttacks,
                SourceRoster::Battlefield,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        assert_eq!(
            validate_creature_attacks_blueprint(&aliased)
                .unwrap_err()
                .code,
            "most_life_semantics_mismatch"
        );

        let collided = CreatureAttacksBlueprint {
            source: SourceRoster::Battlefield,
            shape: AttackBlueprintShape::SourceOrAttachedCreature,
            uses_committed_declaration_snapshot: true,
            aliases_all_seats_most_life: false,
            packed_into_two_attack_subscriptions: true,
            meta: sample_meta(
                BlueprintFamily::CreatureAttacks,
                SourceRoster::Battlefield,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        assert_eq!(
            validate_creature_attacks_blueprint(&collided)
                .unwrap_err()
                .code,
            "attack_stage_collision"
        );

        let lossless = CreatureAttacksBlueprint {
            source: SourceRoster::Battlefield,
            shape: AttackBlueprintShape::MinAttackers {
                subject: AttackCountSubjectKind::SelfAttacker,
                minimum: 3,
                first_combat_phase_this_turn: false,
            },
            uses_committed_declaration_snapshot: true,
            aliases_all_seats_most_life: false,
            packed_into_two_attack_subscriptions: false,
            meta: sample_meta(
                BlueprintFamily::CreatureAttacks,
                SourceRoster::Battlefield,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        let plan = validate_creature_attacks_blueprint(&lossless).expect("valid battalion");
        assert!(plan.lossless_existing_subject);
        assert!(!plan.requires_new_attack_subject);
    }

    #[test]
    fn permanent_enter_self_blueprint_validates_ravenous_bargain_and_hidden_zone() {
        let bargain = PermanentEnterSelfBlueprint {
            active_zone: Zone::Battlefield,
            qualifier: EnterSelfBlueprintQualifier::DeclaredCastCostPaid {
                instances: vec!["front:bargain:1".to_string()],
            },
            intervening: false,
            has_targets: true,
            meta: sample_meta(
                BlueprintFamily::PermanentEnterSelf,
                SourceRoster::Battlefield,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        assert_eq!(
            validate_permanent_enter_self_blueprint(&bargain).unwrap(),
            ObservationStage::Enter
        );

        let bad_ravenous = PermanentEnterSelfBlueprint {
            active_zone: Zone::Battlefield,
            qualifier: EnterSelfBlueprintQualifier::RavenousXAtLeast { minimum_x: 4 },
            intervening: false,
            has_targets: false,
            meta: sample_meta(
                BlueprintFamily::PermanentEnterSelf,
                SourceRoster::Battlefield,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        assert_eq!(
            validate_permanent_enter_self_blueprint(&bad_ravenous)
                .unwrap_err()
                .code,
            "invalid_ravenous_threshold"
        );

        let mut hidden_meta = sample_meta(
            BlueprintFamily::PermanentEnterSelf,
            SourceRoster::Battlefield,
            BlueprintObservationWindow::AfterCommit,
        );
        hidden_meta.reads_private_identity = true;
        hidden_meta.has_authorized_disclosure = true;
        let bad_origin = PermanentEnterSelfBlueprint {
            active_zone: Zone::Battlefield,
            qualifier: EnterSelfBlueprintQualifier::EnteredFromZone {
                zone: Zone::Library,
            },
            intervening: false,
            has_targets: false,
            meta: hidden_meta,
        };
        assert_eq!(
            validate_permanent_enter_self_blueprint(&bad_origin)
                .unwrap_err()
                .code,
            "hidden_info_origin_identity"
        );
    }

    #[test]
    fn spell_cast_blueprint_rejects_contradictions_and_validates_ordinal_bounds() {
        let valid = SpellCastBlueprint {
            active_zone: Zone::Battlefield,
            subject_is_source: false,
            caster: SpellCasterScope::Controller,
            off_turn: Some(true),
            origin: Some(SpellOriginRule::NotFromHandOrNotOwnedByController),
            creature_target_controllers_min: None,
            qualified_ordinal: Some(2),
            qualified_ordinal_negated: false,
            qualified_minimum_colors: Some(2),
            caster_spell_number: Some(2),
            chosen_annotation: Some(ChosenAnnotationKind::ChosenColor),
            kicked: None,
            has_x_cost: Some(true),
            x_cost_spell_number: Some(1),
            source_tapped_required: None,
            meta: sample_meta(
                BlueprintFamily::SpellCast,
                SourceRoster::Battlefield,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        assert_eq!(
            validate_spell_cast_blueprint(&valid).unwrap(),
            ObservationStage::SpellCast
        );

        let mut contradictory = valid;
        contradictory.has_x_cost = Some(false);
        assert_eq!(
            validate_spell_cast_blueprint(&contradictory)
                .unwrap_err()
                .code,
            "contradictory_x_cost_flag"
        );
    }

    #[test]
    fn permanent_enter_blueprint_enforces_face_down_hidden_info_and_stage_uniqueness() {
        let valid_multi = PermanentEnterBlueprint {
            source: SourceRoster::Battlefield,
            cardinality: Cardinality::EachMember,
            limit: None,
            branches: vec![
                PermanentEnterBranchBlueprint::Enter {
                    subject_is_source: false,
                    subject_exclude_source: false,
                    token: Some(false),
                    entering_face_down: true,
                    reads_face_up_characteristics: false,
                    chosen_creature_type: false,
                    mana_value_at_most: Some(3),
                },
                PermanentEnterBranchBlueprint::RoomFullyUnlocked {
                    actor: PlayerRelation::Controller,
                },
                PermanentEnterBranchBlueprint::EnterGraveyard {
                    identity_pinned: true,
                    owner_matches_source: true,
                    conflated_with_put_into_graveyard: false,
                },
            ],
            meta: sample_meta(
                BlueprintFamily::PermanentEnter,
                SourceRoster::Battlefield,
                BlueprintObservationWindow::AfterCommit,
            ),
        };
        let stages = validate_permanent_enter_blueprint(&valid_multi).expect("valid multi-event");
        assert_eq!(
            stages,
            vec![
                ObservationStage::Enter,
                ObservationStage::RoomFullyUnlocked,
                ObservationStage::EnterGraveyard,
            ]
        );

        let mut leak_face_down = valid_multi.clone();
        if let PermanentEnterBranchBlueprint::Enter {
            reads_face_up_characteristics,
            ..
        } = &mut leak_face_down.branches[0]
        {
            *reads_face_up_characteristics = true;
        }
        assert_eq!(
            validate_permanent_enter_blueprint(&leak_face_down)
                .unwrap_err()
                .code,
            "hidden_info_face_down_entry"
        );

        let mut bad_gy_window = valid_multi;
        if let PermanentEnterBranchBlueprint::EnterGraveyard {
            conflated_with_put_into_graveyard,
            ..
        } = &mut bad_gy_window.branches[2]
        {
            *conflated_with_put_into_graveyard = true;
        }
        assert_eq!(
            validate_permanent_enter_blueprint(&bad_gy_window)
                .unwrap_err()
                .code,
            "put_into_graveyard_window_mismatch"
        );
    }
}
