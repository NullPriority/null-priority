//! Wave 8 Batch 2C (`w8_trig_step_begin`) additive `step.begin` trigger lowering & gap classifier.
//!
//! Zero-compile standalone submodule targeting the 278+ commander-legal `step.begin` envelopes
//! audited in Wave 8-4 (`lowering/triggers.rs` -> `unsupported step.begin trigger envelope`).
//! Never drops clauses, never weakens schema-v6 gating, never fabricates missing runtime variants.
//!
//! //! W8_HOOKLIST:
//! //! 1. In `lowering/mod.rs`:
//! //!      mod w8_trig_step_begin;
//! //! 2. In `lowering/triggers.rs`, inside `lower_step_or_draw_subscription` right before the
//! //!    `if ability.event == "step.begin" { ... }` fallback returns `Ok(None)`:
//! //!      if let Some(res) = super::w8_trig_step_begin::try_lower_step_begin_w8(ctx, ability) {
//! //!          return res;
//! //!      }
//! //!    (Pass `ctx: &LoweringContext<'_>` into `lower_step_or_draw_subscription`, or call directly
//! //!    from `lower_trigger` before `lower_step_or_draw_subscription`.)
//! //! 3. Additive runtime variants required to flip `PendingNativeExtension` -> `Lowered`:
//! //!      - `events::InterveningCondition::Public(PublicCondition)`
//! //!      - `events::SourceRoster::Command`
//! //!      - `events::StepPlayer::AttachedPermanentController { required_type: Option<CardType> }`
//! //!      - `events::StepPlayer::AttachedPlayer`
//! //!      - `artifacts::TurnMetric::{AnyCreatureDied, PermanentLeft, PlayerAttacked,
//! //!        NonlandPermanentsEntered, PermanentEntered, CreatureDied, CardDiscarded,
//! //!        CardArrivedGraveyard, CardLeftGraveyard, CreatureAttacked, PlayerLostLifeMax,
//! //!        SpellWarped}`
//! //!      - `artifacts::PublicCondition::{OpponentHasGreaterMetric, UpkeepParticipantHandCount,
//! //!        ControllerHasTheInitiative, SourcePaidImpendingWithTimeCounter, SourceInZone,
//! //!        ControllerHandAdvantage, UniquePlayerMaximum}`

use serde_json::{Map, Value};
use std::fmt;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_nonempty_str,
    exact_str, exact_str_list, exact_u32,
};
use super::input::AbilityIR;
use super::predicates::{parse_card_type, parse_zone};
use super::quantities::{lower_public_condition, lower_public_query};
use crate::game::artifacts::quantity::{
    MAX_PUBLIC_CONDITION_CHILDREN, MAX_PUBLIC_CONDITION_DEPTH, PublicCondition, QueryDomain,
    QueryQuantity, QueryReduction, ZoneScope,
};
use crate::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
use crate::game::artifacts::{AbilityKind, CardType};
use crate::game::events::{
    Cardinality, InterveningCondition, SourceRoster, StepPlayer, Subscription, Timing, UsageLimit,
};
use crate::game::scheduler::Step;
use crate::game::state::Zone;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const COVERAGE_BATCH: &str = "one_or_more_event_batch";
const MIN_SCHEMA_VERSION_W8: u16 = 6;

const FPSC_WRAPPER_KEYS: &[&str] = &["field", "op", "value", "condition"];
const FPSC_PUBLIC_FACT_KEYS: &[&str] = &[
    "kind",
    "amount",
    "counter_name",
    "predicate",
    "quantity",
    "schema_version",
    "fact",
    "fact_parameter",
];
const FPSC_HISTORY_KEYS: &[&str] = &[
    "kind",
    "amount",
    "counter_name",
    "history_query",
    "schema_version",
];
const HISTORY_QUERY_KEYS: &[&str] = &[
    "event",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];
const FPSC_QUERY_KEYS: &[&str] = &[
    "kind",
    "amount",
    "counter_name",
    "predicate",
    "quantity",
    "schema_version",
];
const FPSC_SIMPLE_KEYS: &[&str] = &["kind", "amount", "counter_name", "schema_version"];
const FPSC_UPKEEP_HAND_KEYS: &[&str] = &["comparison", "kind", "schema_version", "threshold"];
const FPSC_COMPOUND_KEYS: &[&str] = &["kind", "amount", "counter_name", "schema_version", "terms"];

const SOURCE_ATTACHMENT_CONTROLLER_KEYS: &[&str] = &["field", "op", "required_type", "value"];
const SOURCE_ATTACHMENT_CONTROLLER_UNTYPED_KEYS: &[&str] = &["field", "op", "value"];
const SOURCE_ATTACHED_PLAYER_KEYS: &[&str] = &["field", "op", "value"];

const STEP_NAMES: &[(&str, Step)] = &[
    ("untap", Step::Untap),
    ("upkeep", Step::Upkeep),
    ("draw", Step::Draw),
    ("precombat_main", Step::PrecombatMain),
    ("beginning_combat", Step::BeginningCombat),
    ("declare_attackers", Step::DeclareAttackers),
    ("declare_blockers", Step::DeclareBlockers),
    ("combat_damage", Step::CombatDamage),
    ("end_combat", Step::EndCombat),
    ("postcombat_main", Step::PostcombatMain),
    ("end_step", Step::End),
    ("end", Step::End),
    ("cleanup", Step::Cleanup),
];

const PHASE_STEP_NAMES: &[(&str, Step)] = &[
    ("precombat_main", Step::PrecombatMain),
    ("postcombat_main", Step::PostcombatMain),
];

// ---------------------------------------------------------------------------
// Typed proposal structs (for genuinely absent native variants)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum StepBeginComparison {
    AtLeast,
    AtMost,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum StepBeginSourceRoster {
    Battlefield,
    Graveyard,
    Command,
}

impl StepBeginSourceRoster {
    pub fn as_native(self) -> Option<SourceRoster> {
        match self {
            Self::Battlefield => Some(SourceRoster::Battlefield),
            Self::Graveyard => Some(SourceRoster::Graveyard),
            Self::Command => None,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum StepBeginPlayerSpec {
    Controller(PlayerRelation),
    Owner,
    /// `source_attachment_controller == $context.player` (e.g. Cursed Land, Unstable Mutation, Feedback).
    AttachedPermanentController {
        required_type: Option<CardType>,
    },
    /// `source_attached_player == $context.player` (e.g. Shadow of the Second Sun).
    AttachedPlayer,
}

impl StepBeginPlayerSpec {
    pub fn as_native(self) -> Option<StepPlayer> {
        match self {
            Self::Controller(rel) => Some(StepPlayer::Controller(rel)),
            Self::Owner => Some(StepPlayer::Owner),
            Self::AttachedPermanentController { .. } | Self::AttachedPlayer => None,
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ProposedTurnMetric {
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
    UnclassifiedHistoryEvent {
        event: String,
        reduction: String,
        scope: ZoneScope,
        hq_schema_version: u32,
        types_all: Vec<String>,
        types_any: Vec<String>,
        excluded_types: Vec<String>,
    },
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ProposedPublicCondition {
    HistoryCount {
        comparison: StepBeginComparison,
        metric: ProposedTurnMetric,
        threshold: i32,
    },
    PublicFact {
        fact: String,
        amount: i32,
        fact_parameter: Option<String>,
    },
    UpkeepParticipantHandCount {
        comparison: StepBeginComparison,
        threshold: i32,
    },
    SourceInZone {
        zone: Zone,
    },
    SourceBattlefieldState {
        tapped: Option<bool>,
        enchanted: Option<bool>,
        equipped: Option<bool>,
    },
    All(Vec<StepBeginInterveningSpec>),
    Any(Vec<StepBeginInterveningSpec>),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum StepBeginInterveningSpec {
    /// Already representable on `events::InterveningCondition` today.
    NativeIntervening(InterveningCondition),
    /// Already lowered by `quantities::lower_public_condition`, pending `InterveningCondition::Public`.
    NativePublic(PublicCondition),
    /// Parsed and validated, pending an additive variant in `artifacts::quantity` / `events`.
    Proposed(ProposedPublicCondition),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct StepBeginSpec {
    pub source: StepBeginSourceRoster,
    pub step: Step,
    pub player: StepBeginPlayerSpec,
    pub limit: Option<UsageLimit>,
    pub intervening: Option<StepBeginInterveningSpec>,
}

// ---------------------------------------------------------------------------
// Typed gap descriptors (fail-closed, zero silent clause dropping)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum StepBeginGap {
    MissingSourceRosterCommand,
    MissingStepPlayerAttachedPermanentController {
        required_type: Option<CardType>,
    },
    MissingStepPlayerAttachedPlayer,
    MissingInterveningPublicWrapper {
        condition_variant: &'static str,
    },
    MissingTurnMetric {
        metric: ProposedTurnMetric,
    },
    MissingPublicFact {
        fact: String,
        amount: i32,
        fact_parameter: Option<String>,
    },
    MissingUpkeepParticipantHandCount {
        comparison: StepBeginComparison,
        threshold: i32,
    },
    MissingSourceMatchesQueryZone {
        zone: Zone,
    },
    MissingSourceMatchesQueryState {
        tapped: Option<bool>,
        enchanted: Option<bool>,
        equipped: Option<bool>,
    },
    MissingGraveyardCountIntervening {
        minimum: i32,
    },
    MissingCombinatorSupport {
        combinator: &'static str,
        child_gaps: Vec<StepBeginGap>,
    },
    MissingGraveyardNonOwnerUpkeepSupport,
    MissingGraveyardStepLimitSupport,
}

impl StepBeginGap {
    pub fn gap_code(&self) -> &'static str {
        match self {
            Self::MissingSourceRosterCommand => "missing_source_roster_command",
            Self::MissingStepPlayerAttachedPermanentController { .. } => {
                "missing_step_player_attached_permanent_controller"
            }
            Self::MissingStepPlayerAttachedPlayer => "missing_step_player_attached_player",
            Self::MissingInterveningPublicWrapper { .. } => "missing_intervening_public_wrapper",
            Self::MissingTurnMetric { .. } => "missing_turn_metric",
            Self::MissingPublicFact { .. } => "missing_public_fact",
            Self::MissingUpkeepParticipantHandCount { .. } => {
                "missing_upkeep_participant_hand_count"
            }
            Self::MissingSourceMatchesQueryZone { .. } => "missing_source_matches_query_zone",
            Self::MissingSourceMatchesQueryState { .. } => "missing_source_matches_query_state",
            Self::MissingGraveyardCountIntervening { .. } => "missing_graveyard_count_intervening",
            Self::MissingCombinatorSupport { .. } => "missing_combinator_support",
            Self::MissingGraveyardNonOwnerUpkeepSupport => {
                "missing_graveyard_non_owner_upkeep_support"
            }
            Self::MissingGraveyardStepLimitSupport => "missing_graveyard_step_limit_support",
        }
    }
}

impl fmt::Display for StepBeginGap {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::MissingSourceRosterCommand => {
                write!(f, "step.begin in command zone requires SourceRoster::Command")
            }
            Self::MissingStepPlayerAttachedPermanentController { required_type } => write!(
                f,
                "step.begin requires StepPlayer::AttachedPermanentController (required_type={required_type:?})"
            ),
            Self::MissingStepPlayerAttachedPlayer => {
                write!(f, "step.begin requires StepPlayer::AttachedPlayer")
            }
            Self::MissingInterveningPublicWrapper { condition_variant } => write!(
                f,
                "step.begin intervening `{condition_variant}` requires InterveningCondition::Public"
            ),
            Self::MissingTurnMetric { metric } => {
                write!(f, "step.begin requires TurnMetric variant for {metric:?}")
            }
            Self::MissingPublicFact {
                fact,
                amount,
                fact_parameter,
            } => write!(
                f,
                "step.begin requires PublicCondition variant for fact `{fact}` (amount={amount}, param={fact_parameter:?})"
            ),
            Self::MissingUpkeepParticipantHandCount {
                comparison,
                threshold,
            } => write!(
                f,
                "step.begin requires PublicCondition::UpkeepParticipantHandCount ({comparison:?} {threshold})"
            ),
            Self::MissingSourceMatchesQueryZone { zone } => write!(
                f,
                "step.begin source_matches_query requires non-battlefield zone check ({zone:?})"
            ),
            Self::MissingSourceMatchesQueryState {
                tapped,
                enchanted,
                equipped,
            } => write!(
                f,
                "step.begin source_matches_query requires state_predicate support (tapped={tapped:?}, enchanted={enchanted:?}, equipped={equipped:?})"
            ),
            Self::MissingGraveyardCountIntervening { minimum } => write!(
                f,
                "step.begin graveyard query_count_at_least (minimum={minimum}) requires InterveningCondition::Public"
            ),
            Self::MissingCombinatorSupport {
                combinator,
                child_gaps,
            } => write!(
                f,
                "step.begin `{combinator}` combinator has {} unresolved gap(s)",
                child_gaps.len()
            ),
            Self::MissingGraveyardNonOwnerUpkeepSupport => write!(
                f,
                "step.begin from graveyard requires StepPlayer::Owner and Step::Upkeep"
            ),
            Self::MissingGraveyardStepLimitSupport => write!(
                f,
                "step.begin from graveyard does not currently support trigger_limit"
            ),
        }
    }
}

#[derive(Clone, Debug, PartialEq)]
pub enum StepBeginClassification {
    /// Completely lowered into a closed native `AbilityKind::Triggered` subscription today.
    Lowered(AbilityKind),
    /// Strictly parsed and validated with zero dropped clauses; blocked only by named gaps.
    PendingNativeExtension {
        spec: StepBeginSpec,
        gaps: Vec<StepBeginGap>,
    },
    /// Not a `step.begin` envelope eligible for this submodule.
    NotApplicable,
    /// Malformed or schema-invalid envelope.
    Rejected(LoweringError),
}

// ---------------------------------------------------------------------------
// Public / crate-internal entrypoints
// ---------------------------------------------------------------------------

/// Hook-ready wrapper for `lowering/triggers.rs`.
///
/// - Returns `None` when the ability is not handled here (caller falls through).
/// - Returns `Some(Ok(kind))` when lowered cleanly into a native `Subscription`.
/// - Returns `Some(Err(err))` when pending an absent native variant or strictly malformed,
///   so zero clauses are ever silently dropped.
pub(super) fn try_lower_step_begin_w8(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> Option<LoweringResult<AbilityKind>> {
    match classify_step_begin_w8(ctx, ability) {
        StepBeginClassification::NotApplicable => None,
        StepBeginClassification::Lowered(kind) => Some(Ok(kind)),
        StepBeginClassification::Rejected(err) => Some(Err(err)),
        StepBeginClassification::PendingNativeExtension { gaps, .. } => {
            let summary = gaps
                .iter()
                .map(ToString::to_string)
                .collect::<Vec<_>>()
                .join("; ");
            Some(Err(LoweringError::native(format!(
                "step.begin w8 pending native extension: {summary}"
            ))))
        }
    }
}

/// Strictly classify one `step.begin` ability IR under schema-v6 rules.
pub(super) fn classify_step_begin_w8(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> StepBeginClassification {
    if ability.event != "step.begin" || ability.has_coverage(COVERAGE_BATCH) {
        return StepBeginClassification::NotApplicable;
    }
    let Some(source) = parse_source_roster(&ability.active_zone) else {
        return StepBeginClassification::NotApplicable;
    };
    if ctx.schema_version < MIN_SCHEMA_VERSION_W8 {
        return StepBeginClassification::Rejected(LoweringError::native(format!(
            "step.begin w8 lowering requires schema-v{MIN_SCHEMA_VERSION_W8} (got v{})",
            ctx.schema_version
        )));
    }
    let limit = match parse_live_limit(ability.trigger_limit.as_ref()) {
        Ok(limit) => limit,
        Err(err) => return StepBeginClassification::Rejected(err),
    };
    let Some(condition) = ability
        .event_condition
        .as_ref()
        .filter(|val| !val.is_null())
    else {
        return StepBeginClassification::NotApplicable;
    };

    let spec = match parse_step_begin_spec(ctx.schema_version, source, limit, condition) {
        Ok(Some(spec)) => spec,
        Ok(None) => return StepBeginClassification::NotApplicable,
        Err(err) => return StepBeginClassification::Rejected(err),
    };

    let mut gaps = Vec::new();
    collect_spec_gaps(&spec, &mut gaps);
    if gaps.is_empty() {
        let Some(native_source) = spec.source.as_native() else {
            return StepBeginClassification::PendingNativeExtension {
                spec,
                gaps: vec![StepBeginGap::MissingSourceRosterCommand],
            };
        };
        let Some(native_player) = spec.player.as_native() else {
            return StepBeginClassification::PendingNativeExtension { spec, gaps };
        };
        let native_intervening = match &spec.intervening {
            None => None,
            Some(StepBeginInterveningSpec::NativeIntervening(cond)) => Some(cond.clone()),
            Some(_) => {
                return StepBeginClassification::Rejected(LoweringError::native(
                    "internal error: non-native intervening condition produced zero gaps",
                ));
            }
        };
        let subscription = Subscription {
            source: native_source,
            timing: Timing::Step {
                step: spec.step,
                player: native_player,
            },
            cardinality: Cardinality::EachMember,
            limit: spec.limit,
            intervening: native_intervening,
        };
        if let Err(err) = subscription.validate() {
            return StepBeginClassification::Rejected(LoweringError::native(err.to_string()));
        }
        return StepBeginClassification::Lowered(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        });
    }

    StepBeginClassification::PendingNativeExtension { spec, gaps }
}

// ---------------------------------------------------------------------------
// Strict JSON helpers (never conflate bool/int/float/string)
// ---------------------------------------------------------------------------

fn map_has_exact_keys(map: &Map<String, Value>, keys: &[&str]) -> bool {
    map.len() == keys.len() && keys.iter().all(|k| map.contains_key(*k))
}

fn parse_source_roster(zone: &str) -> Option<StepBeginSourceRoster> {
    match zone {
        "battlefield" => Some(StepBeginSourceRoster::Battlefield),
        "graveyard" => Some(StepBeginSourceRoster::Graveyard),
        "command" => Some(StepBeginSourceRoster::Command),
        _ => None,
    }
}

fn parse_live_limit(raw: Option<&Value>) -> LoweringResult<Option<UsageLimit>> {
    let Some(raw) = raw.filter(|val| !val.is_null()) else {
        return Ok(None);
    };
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("step.begin trigger_limit must be an object"))?;
    if !map_has_exact_keys(map, &["kind", "schema_version"]) {
        return Err(LoweringError::native(
            "step.begin trigger_limit requires exact keys `kind`, `schema_version`",
        ));
    }
    let kind = exact_str(&map["kind"], "trigger_limit.kind")?;
    let sv = exact_u32(&map["schema_version"], "trigger_limit.schema_version")?;
    if kind == "once_per_turn" && sv == 1 {
        Ok(Some(UsageLimit::OncePerTurnLiveIncarnation))
    } else {
        Err(LoweringError::native(format!(
            "unsupported step.begin trigger_limit kind=`{kind}` schema_version={sv}"
        )))
    }
}

fn parse_step_name(name: &str) -> Option<Step> {
    STEP_NAMES
        .iter()
        .find_map(|&(key, step)| (key == name).then_some(step))
}

fn parse_phase_step_name(name: &str) -> Option<Step> {
    PHASE_STEP_NAMES
        .iter()
        .find_map(|&(key, step)| (key == name).then_some(step))
}

fn parse_zone_scope(raw: &str) -> LoweringResult<ZoneScope> {
    match raw {
        "controller" => Ok(ZoneScope::Controller),
        "opponent" | "opponents" => Ok(ZoneScope::Opponent),
        "any_player" | "all_players" => Ok(ZoneScope::AllPlayers),
        _ => Err(LoweringError::native(format!(
            "unsupported step.begin history relation `{raw}`"
        ))),
    }
}

fn parse_card_type_list(raw: &Value, label: &str) -> LoweringResult<Vec<CardType>> {
    let names = exact_str_list(raw, label)?;
    let mut out = Vec::with_capacity(names.len());
    for name in names {
        out.push(parse_card_type(name)?);
    }
    Ok(out)
}

fn extract_conjuncts<'a>(node: &'a Value) -> LoweringResult<Vec<&'a Value>> {
    if let Some(map) = node.as_object() {
        if map.len() == 1 {
            if let Some(all_val) = map.get("all") {
                let items = all_val.as_array().ok_or_else(|| {
                    LoweringError::native("step.begin `all` condition must be an array")
                })?;
                if items.is_empty() {
                    return Err(LoweringError::native(
                        "step.begin `all` condition cannot be empty",
                    ));
                }
                return Ok(items.iter().collect());
            }
        }
    }
    Ok(vec![node])
}

fn is_atom<'a>(node: &'a Value, field: &str, op: &str) -> Option<&'a Value> {
    let map = node.as_object()?;
    if map.get("field").and_then(Value::as_str) == Some(field)
        && map.get("op").and_then(Value::as_str) == Some(op)
    {
        map.get("value")
    } else {
        None
    }
}

// ---------------------------------------------------------------------------
// Top-level step.begin condition parser
// ---------------------------------------------------------------------------

fn parse_step_begin_spec(
    schema_version: u16,
    source: StepBeginSourceRoster,
    limit: Option<UsageLimit>,
    condition: &Value,
) -> LoweringResult<Option<StepBeginSpec>> {
    let clauses = extract_conjuncts(condition)?;
    let mut direct_step: Option<Step> = None;
    let mut saw_main = false;
    let mut phase_step: Option<Step> = None;
    let mut player: Option<StepBeginPlayerSpec> = None;
    let mut intervening: Option<StepBeginInterveningSpec> = None;

    for clause in clauses {
        let Some(map) = clause.as_object() else {
            return Err(LoweringError::native(
                "step.begin condition clause must be a JSON object",
            ));
        };
        let Some(field) = map.get("field").and_then(Value::as_str) else {
            return Ok(None);
        };
        match field {
            "step" => {
                let Some(val) = is_atom(clause, "step", "eq") else {
                    return Err(LoweringError::native(
                        "step.begin `step` clause must use op `eq`",
                    ));
                };
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "step.begin `step` clause has unexpected keys",
                    ));
                }
                let name = exact_str(val, "step.value")?;
                if direct_step.is_some() || saw_main {
                    return Err(LoweringError::native("duplicate `step` clause on step.begin"));
                }
                if name == "main" {
                    saw_main = true;
                } else {
                    direct_step = Some(parse_step_name(name).ok_or_else(|| {
                        LoweringError::native(format!("unsupported step.begin step `{name}`"))
                    })?);
                }
            }
            "phase" => {
                let Some(val) = is_atom(clause, "phase", "eq") else {
                    return Err(LoweringError::native(
                        "step.begin `phase` clause must use op `eq`",
                    ));
                };
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "step.begin `phase` clause has unexpected keys",
                    ));
                }
                let name = exact_str(val, "phase.value")?;
                if phase_step.is_some() {
                    return Err(LoweringError::native(
                        "duplicate `phase` clause on step.begin",
                    ));
                }
                phase_step = Some(parse_phase_step_name(name).ok_or_else(|| {
                    LoweringError::native(format!("unsupported step.begin phase `{name}`"))
                })?);
            }
            "player" => {
                if player.is_some() {
                    return Err(LoweringError::native(
                        "duplicate player relation clause on step.begin",
                    ));
                }
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "step.begin `player` clause has unexpected keys",
                    ));
                }
                let op = exact_str(&map["op"], "player.op")?;
                let val = exact_str(&map["value"], "player.value")?;
                player = Some(match (op, val) {
                    ("eq", "$source.owner") => StepBeginPlayerSpec::Owner,
                    ("eq", "$source.controller") => {
                        StepBeginPlayerSpec::Controller(PlayerRelation::Controller)
                    }
                    ("ne", "$source.controller") => {
                        StepBeginPlayerSpec::Controller(PlayerRelation::Opponent)
                    }
                    _ => {
                        return Err(LoweringError::native(format!(
                            "unsupported step.begin player relation ({op}, {val})"
                        )));
                    }
                });
            }
            "active_player" => {
                if player.is_some() {
                    return Err(LoweringError::native(
                        "duplicate active_player relation clause on step.begin",
                    ));
                }
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "step.begin `active_player` clause has unexpected keys",
                    ));
                }
                let op = exact_str(&map["op"], "active_player.op")?;
                let val = exact_str(&map["value"], "active_player.value")?;
                player = Some(match (op, val) {
                    ("eq", "$source.controller") => {
                        StepBeginPlayerSpec::Controller(PlayerRelation::Controller)
                    }
                    ("ne", "$source.controller") => {
                        StepBeginPlayerSpec::Controller(PlayerRelation::Opponent)
                    }
                    _ => {
                        return Err(LoweringError::native(format!(
                            "unsupported step.begin active_player relation ({op}, {val})"
                        )));
                    }
                });
            }
            "source_attachment_controller" => {
                if player.is_some() {
                    return Err(LoweringError::native(
                        "duplicate attachment controller clause on step.begin",
                    ));
                }
                player = Some(parse_source_attachment_controller(map)?);
            }
            "source_attached_player" => {
                if player.is_some() {
                    return Err(LoweringError::native(
                        "duplicate attached player clause on step.begin",
                    ));
                }
                player = Some(parse_source_attached_player(map)?);
            }
            "fixed_public_state_condition" => {
                if intervening.is_some() {
                    return Err(LoweringError::native(
                        "step.begin carries multiple fixed_public_state_condition clauses",
                    ));
                }
                intervening = Some(parse_fixed_public_state_wrapper(schema_version, map, 0)?);
            }
            _ => return Ok(None),
        }
    }

    let step = match (direct_step, saw_main, phase_step) {
        (Some(step), false, None) => step,
        (None, true, Some(step)) => step,
        _ => return Ok(None),
    };

    Ok(Some(StepBeginSpec {
        source,
        step,
        player: player.unwrap_or(StepBeginPlayerSpec::Controller(PlayerRelation::Any)),
        limit,
        intervening,
    }))
}

fn parse_source_attachment_controller(
    map: &Map<String, Value>,
) -> LoweringResult<StepBeginPlayerSpec> {
    let has_type = map_has_exact_keys(map, SOURCE_ATTACHMENT_CONTROLLER_KEYS);
    let untyped = map_has_exact_keys(map, SOURCE_ATTACHMENT_CONTROLLER_UNTYPED_KEYS);
    if !has_type && !untyped {
        return Err(LoweringError::native(
            "source_attachment_controller clause has unexpected keys",
        ));
    }
    if exact_str(&map["op"], "source_attachment_controller.op")? != "eq"
        || exact_str(&map["value"], "source_attachment_controller.value")? != "$context.player"
    {
        return Err(LoweringError::native(
            "source_attachment_controller must check `eq $context.player`",
        ));
    }
    let required_type = if has_type {
        match map["required_type"].as_str() {
            Some("permanent") => None,
            Some(raw) => Some(parse_card_type(raw)?),
            None => {
                return Err(LoweringError::native(
                    "source_attachment_controller.required_type must be a string",
                ));
            }
        }
    } else {
        None
    };
    Ok(StepBeginPlayerSpec::AttachedPermanentController { required_type })
}

fn parse_source_attached_player(map: &Map<String, Value>) -> LoweringResult<StepBeginPlayerSpec> {
    if !map_has_exact_keys(map, SOURCE_ATTACHED_PLAYER_KEYS) {
        return Err(LoweringError::native(
            "source_attached_player clause has unexpected keys",
        ));
    }
    if exact_str(&map["op"], "source_attached_player.op")? != "eq"
        || exact_str(&map["value"], "source_attached_player.value")? != "$context.player"
    {
        return Err(LoweringError::native(
            "source_attached_player must check `eq $context.player`",
        ));
    }
    Ok(StepBeginPlayerSpec::AttachedPlayer)
}

// ---------------------------------------------------------------------------
// fixed_public_state_condition parsers
// ---------------------------------------------------------------------------

fn parse_fixed_public_state_wrapper(
    schema_version: u16,
    map: &Map<String, Value>,
    depth: usize,
) -> LoweringResult<StepBeginInterveningSpec> {
    if !map_has_exact_keys(map, FPSC_WRAPPER_KEYS) {
        return Err(LoweringError::native(
            "fixed_public_state_condition requires exact keys `field`, `op`, `value`, `condition`",
        ));
    }
    let op = exact_str(&map["op"], "fixed_public_state_condition.op")?;
    if !matches!(op, "truthy" | "eq") {
        return Err(LoweringError::native(format!(
            "unsupported fixed_public_state_condition op `{op}`"
        )));
    }
    if !exact_bool(&map["value"], "fixed_public_state_condition.value")? {
        return Err(LoweringError::native(
            "fixed_public_state_condition.value must be literal `true`",
        ));
    }
    parse_condition_payload(schema_version, &map["condition"], depth)
}

fn parse_condition_payload(
    schema_version: u16,
    raw: &Value,
    depth: usize,
) -> LoweringResult<StepBeginInterveningSpec> {
    if depth > MAX_PUBLIC_CONDITION_DEPTH {
        return Err(LoweringError::native(
            "step.begin intervening condition exceeds maximum nesting depth",
        ));
    }
    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native("fixed_public_state_condition.condition must be an object")
    })?;
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| LoweringError::native("condition missing `kind`"))?,
        "condition.kind",
    )?;
    let cond_sv = exact_u32(
        map.get("schema_version")
            .ok_or_else(|| LoweringError::native("condition missing `schema_version`"))?,
        "condition.schema_version",
    )?;

    // 1. Compound combinators (`all` / `any`, sv=6)
    if matches!(kind, "all" | "any") {
        return parse_combinator_spec(schema_version, map, kind, cond_sv, depth);
    }

    // 2. Native-first attempt: anything already lowered cleanly by `quantities::lower_public_condition`
    //    becomes `NativePublic` (or `NativeIntervening` for closed battlefield count queries).
    if let Ok(public_cond) = lower_public_condition(raw, schema_version) {
        if let Some(native_ic) = try_promote_to_native_intervening(&public_cond) {
            return Ok(StepBeginInterveningSpec::NativeIntervening(native_ic));
        }
        return Ok(StepBeginInterveningSpec::NativePublic(public_cond));
    }

    // 3. Dedicated W8 parsers for every remaining corpus-verified envelope:
    match kind {
        "history_count_at_least" | "history_count_at_most" => {
            parse_history_count_spec(map, kind, cond_sv)
        }
        "public_fact_at_least" => parse_public_fact_spec(map, cond_sv),
        "source_matches_query" => parse_source_matches_query_spec(map, cond_sv),
        "upkeep_participant_hand_count" => parse_upkeep_participant_hand_count(map, cond_sv),
        "query_count_at_least" => parse_graveyard_query_count(schema_version, map, cond_sv),
        "controller_noncreature_spell_cast_count_at_least" | "controller_is_monarch" => {
            if !map_has_exact_keys(map, FPSC_SIMPLE_KEYS) || cond_sv != 1 {
                return Err(LoweringError::native(format!(
                    "malformed `{kind}` condition envelope (sv={cond_sv})"
                )));
            }
            // Should have succeeded via `lower_public_condition` when schema_version >= 6.
            Err(LoweringError::native(format!(
                "`{kind}` condition failed native lowering under schema-v{schema_version}"
            )))
        }
        _ => Err(LoweringError::native(format!(
            "unrecognized step.begin intervening condition kind `{kind}` (sv={cond_sv})"
        ))),
    }
}

fn try_promote_to_native_intervening(cond: &PublicCondition) -> Option<InterveningCondition> {
    match cond {
        PublicCondition::QuantityAtLeast {
            quantity, minimum, ..
        } if quantity.domain == QueryDomain::Battlefield
            && quantity.reduction == QueryReduction::Count
            && *minimum >= 0 =>
        {
            let ic = InterveningCondition::BattlefieldCountAtLeast {
                quantity: quantity.clone(),
                minimum: *minimum,
            };
            Some(ic)
        }
        PublicCondition::QuantityAtMost { quantity, maximum }
            if quantity.domain == QueryDomain::Battlefield
                && quantity.reduction == QueryReduction::Count
                && *maximum >= 0 =>
        {
            let ic = InterveningCondition::BattlefieldCountAtMost {
                quantity: quantity.clone(),
                maximum: *maximum,
            };
            Some(ic)
        }
        _ => None,
    }
}

fn parse_combinator_spec(
    schema_version: u16,
    map: &Map<String, Value>,
    kind: &str,
    cond_sv: u32,
    depth: usize,
) -> LoweringResult<StepBeginInterveningSpec> {
    if !map_has_exact_keys(map, FPSC_COMPOUND_KEYS)
        || cond_sv != 6
        || !map["amount"].is_null()
        || !map["counter_name"].is_null()
    {
        return Err(LoweringError::native(format!(
            "malformed `{kind}` compound condition envelope on step.begin"
        )));
    }
    let raw_terms = map["terms"]
        .as_array()
        .ok_or_else(|| LoweringError::native("compound condition `terms` must be an array"))?;
    if raw_terms.is_empty() {
        return Err(LoweringError::native(
            "compound step.begin condition cannot be empty",
        ));
    }
    if raw_terms.len() > MAX_PUBLIC_CONDITION_CHILDREN {
        return Err(LoweringError::native(
            "compound step.begin condition exceeds maximum branch count",
        ));
    }
    let mut parsed_terms = Vec::with_capacity(raw_terms.len());
    for term in raw_terms {
        parsed_terms.push(parse_condition_payload(schema_version, term, depth + 1)?);
    }
    let proposed = if kind == "all" {
        ProposedPublicCondition::All(parsed_terms)
    } else {
        ProposedPublicCondition::Any(parsed_terms)
    };
    Ok(StepBeginInterveningSpec::Proposed(proposed))
}

fn parse_history_count_spec(
    map: &Map<String, Value>,
    kind: &str,
    cond_sv: u32,
) -> LoweringResult<StepBeginInterveningSpec> {
    if !map_has_exact_keys(map, FPSC_HISTORY_KEYS) || cond_sv != 8 || !map["counter_name"].is_null()
    {
        return Err(LoweringError::native(
            "malformed history_count condition envelope on step.begin (expected sv=8)",
        ));
    }
    let threshold = exact_i32(&map["amount"], "history_count.amount")?;
    if threshold < 0 {
        return Err(LoweringError::native(
            "history_count threshold must be non-negative",
        ));
    }
    let comparison = match kind {
        "history_count_at_least" => StepBeginComparison::AtLeast,
        "history_count_at_most" => StepBeginComparison::AtMost,
        _ => unreachable!(),
    };
    let hq = map["history_query"]
        .as_object()
        .ok_or_else(|| LoweringError::native("history_query must be a JSON object"))?;
    if !map_has_exact_keys(hq, HISTORY_QUERY_KEYS) {
        return Err(LoweringError::native(
            "history_query does not match expected schema keys",
        ));
    }
    let hq_sv = exact_u32(&hq["schema_version"], "history_query.schema_version")?;
    if hq_sv == 0 {
        return Err(LoweringError::native(
            "history_query.schema_version must be positive",
        ));
    }
    let scope = parse_zone_scope(exact_str(&hq["relation"], "history_query.relation")?)?;
    let event = exact_str(&hq["event"], "history_query.event")?;
    let reduction = exact_str(&hq["reduction"], "history_query.reduction")?;
    let types_all = parse_card_type_list(&hq["types_all"], "history_query.types_all")?;
    let types_any = parse_card_type_list(&hq["types_any"], "history_query.types_any")?;
    let excluded_types =
        parse_card_type_list(&hq["excluded_types"], "history_query.excluded_types")?;

    let metric = match (
        event,
        reduction,
        types_all.as_slice(),
        types_any.as_slice(),
        excluded_types.as_slice(),
    ) {
        ("creature_died", "count", [], [], []) => ProposedTurnMetric::CreatureDied { scope },
        ("permanent_died", "count", [], [], []) => ProposedTurnMetric::PermanentDied { scope },
        ("permanent_left", "count", [], [], excluded) => ProposedTurnMetric::PermanentLeft {
            scope,
            excluded_types: excluded.to_vec(),
        },
        ("permanent_entered", "count", ta, tn, []) => ProposedTurnMetric::PermanentEntered {
            scope,
            types_all: ta.to_vec(),
            types_any: tn.to_vec(),
        },
        ("card_discarded", "count", [], [], []) => ProposedTurnMetric::CardDiscarded { scope },
        ("card_arrived_graveyard", "count", ta, tn, []) => {
            ProposedTurnMetric::CardArrivedGraveyard {
                scope,
                types_all: ta.to_vec(),
                types_any: tn.to_vec(),
            }
        }
        ("permanent_arrived_graveyard", "count", ta, tn, []) => {
            ProposedTurnMetric::PermanentArrivedGraveyard {
                scope,
                types_all: ta.to_vec(),
                types_any: tn.to_vec(),
            }
        }
        ("card_left_graveyard", "count", [], [], []) => {
            ProposedTurnMetric::CardLeftGraveyard { scope }
        }
        ("card_arrived_exile", "count", [], [], []) => {
            ProposedTurnMetric::CardArrivedExile { scope }
        }
        ("permanent_arrived_hand", "count", [], [], []) => {
            ProposedTurnMetric::PermanentArrivedHand { scope }
        }
        ("creature_attacked", "count", [], [], []) => {
            ProposedTurnMetric::CreatureAttacked { scope }
        }
        ("player_lost_life", "max_player_amount", [], [], []) => {
            ProposedTurnMetric::PlayerLostLifeMax { scope }
        }
        ("spell_warped", "count", [], [], []) => ProposedTurnMetric::SpellWarped,
        _ => ProposedTurnMetric::UnclassifiedHistoryEvent {
            event: event.to_string(),
            reduction: reduction.to_string(),
            scope,
            hq_schema_version: hq_sv,
            types_all: exact_str_list(&hq["types_all"], "history_query.types_all")?
                .into_iter()
                .map(str::to_string)
                .collect(),
            types_any: exact_str_list(&hq["types_any"], "history_query.types_any")?
                .into_iter()
                .map(str::to_string)
                .collect(),
            excluded_types: exact_str_list(&hq["excluded_types"], "history_query.excluded_types")?
                .into_iter()
                .map(str::to_string)
                .collect(),
        },
    };

    Ok(StepBeginInterveningSpec::Proposed(
        ProposedPublicCondition::HistoryCount {
            comparison,
            metric,
            threshold,
        },
    ))
}

fn parse_public_fact_spec(
    map: &Map<String, Value>,
    cond_sv: u32,
) -> LoweringResult<StepBeginInterveningSpec> {
    if !map_has_exact_keys(map, FPSC_PUBLIC_FACT_KEYS)
        || !matches!(cond_sv, 4 | 6)
        || !map["counter_name"].is_null()
        || !map["predicate"].is_null()
        || !map["quantity"].is_null()
    {
        return Err(LoweringError::native(
            "malformed public_fact_at_least condition envelope on step.begin",
        ));
    }
    let fact = exact_nonempty_str(&map["fact"], "public_fact.fact")?;
    let amount = exact_i32(&map["amount"], "public_fact.amount")?;
    if amount < 0 {
        return Err(LoweringError::native(
            "public_fact_at_least amount must be non-negative",
        ));
    }
    let fact_parameter = if map["fact_parameter"].is_null() {
        None
    } else {
        Some(exact_nonempty_str(&map["fact_parameter"], "public_fact.fact_parameter")?.to_string())
    };
    Ok(StepBeginInterveningSpec::Proposed(
        ProposedPublicCondition::PublicFact {
            fact: fact.to_string(),
            amount,
            fact_parameter,
        },
    ))
}

fn parse_source_matches_query_spec(
    map: &Map<String, Value>,
    cond_sv: u32,
) -> LoweringResult<StepBeginInterveningSpec> {
    if !map_has_exact_keys(map, FPSC_QUERY_KEYS)
        || cond_sv != 2
        || !map["amount"].is_null()
        || !map["counter_name"].is_null()
        || !map["quantity"].is_null()
    {
        return Err(LoweringError::native(
            "malformed source_matches_query condition envelope (expected sv=2)",
        ));
    }
    let pred = map["predicate"]
        .as_object()
        .ok_or_else(|| LoweringError::native("source_matches_query.predicate must be an object"))?;
    let zones = exact_str_list(
        pred.get("zones")
            .ok_or_else(|| LoweringError::native("source_matches_query predicate missing zones"))?,
        "source_matches_query.predicate.zones",
    )?;
    if zones.len() != 1 {
        return Err(LoweringError::native(
            "source_matches_query requires exactly one zone",
        ));
    }
    let zone = parse_zone(zones[0])?;
    if zone != Zone::Battlefield {
        return Ok(StepBeginInterveningSpec::Proposed(
            ProposedPublicCondition::SourceInZone { zone },
        ));
    }
    let state_pred = pred
        .get("state_predicate")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "unsupported battlefield source_matches_query without state_predicate",
            )
        })?;
    let opt_bool = |key: &str| -> LoweringResult<Option<bool>> {
        match state_pred.get(key) {
            None | Some(Value::Null) => Ok(None),
            Some(val) => Ok(Some(exact_bool(val, key)?)),
        }
    };
    let tapped = opt_bool("tapped")?;
    let enchanted = opt_bool("enchanted")?;
    let equipped = opt_bool("equipped")?;
    if tapped.is_none() && enchanted.is_none() && equipped.is_none() {
        return Err(LoweringError::native(
            "source_matches_query state_predicate carries no recognized boolean state field",
        ));
    }
    Ok(StepBeginInterveningSpec::Proposed(
        ProposedPublicCondition::SourceBattlefieldState {
            tapped,
            enchanted,
            equipped,
        },
    ))
}

fn parse_upkeep_participant_hand_count(
    map: &Map<String, Value>,
    cond_sv: u32,
) -> LoweringResult<StepBeginInterveningSpec> {
    if !map_has_exact_keys(map, FPSC_UPKEEP_HAND_KEYS) || cond_sv != 1 {
        return Err(LoweringError::native(
            "malformed upkeep_participant_hand_count envelope (expected sv=1)",
        ));
    }
    let comparison = match exact_str(&map["comparison"], "upkeep_hand.comparison")? {
        "at_least" => StepBeginComparison::AtLeast,
        "at_most" => StepBeginComparison::AtMost,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported upkeep_participant_hand_count comparison `{other}`"
            )));
        }
    };
    let threshold = exact_i32(&map["threshold"], "upkeep_hand.threshold")?;
    if threshold < 0 {
        return Err(LoweringError::native(
            "upkeep_participant_hand_count threshold must be non-negative",
        ));
    }
    Ok(StepBeginInterveningSpec::Proposed(
        ProposedPublicCondition::UpkeepParticipantHandCount {
            comparison,
            threshold,
        },
    ))
}

fn parse_graveyard_query_count(
    schema_version: u16,
    map: &Map<String, Value>,
    cond_sv: u32,
) -> LoweringResult<StepBeginInterveningSpec> {
    if !map_has_exact_keys(map, FPSC_QUERY_KEYS)
        || cond_sv != 2
        || !map["counter_name"].is_null()
        || !map["predicate"].is_null()
    {
        return Err(LoweringError::native(
            "malformed query_count_at_least envelope (expected sv=2)",
        ));
    }
    let minimum = exact_i32(&map["amount"], "query_count_at_least.amount")?;
    if minimum < 0 {
        return Err(LoweringError::native(
            "query_count_at_least amount must be non-negative",
        ));
    }
    let quantity: QueryQuantity = lower_public_query(&map["quantity"], schema_version)?;
    let cond = PublicCondition::QuantityAtLeast {
        subject: crate::game::artifacts::quantity::ConditionSubject::Source,
        quantity,
        minimum,
    };
    Ok(StepBeginInterveningSpec::NativePublic(cond))
}

// ---------------------------------------------------------------------------
// Gap collection
// ---------------------------------------------------------------------------

fn collect_spec_gaps(spec: &StepBeginSpec, gaps: &mut Vec<StepBeginGap>) {
    if spec.source == StepBeginSourceRoster::Command {
        gaps.push(StepBeginGap::MissingSourceRosterCommand);
    }
    if spec.source == StepBeginSourceRoster::Graveyard {
        if !matches!(spec.player, StepBeginPlayerSpec::Owner) || spec.step != Step::Upkeep {
            gaps.push(StepBeginGap::MissingGraveyardNonOwnerUpkeepSupport);
        }
        if spec.limit.is_some() {
            gaps.push(StepBeginGap::MissingGraveyardStepLimitSupport);
        }
    }
    match spec.player {
        StepBeginPlayerSpec::AttachedPermanentController { required_type } => {
            gaps.push(StepBeginGap::MissingStepPlayerAttachedPermanentController {
                required_type,
            });
        }
        StepBeginPlayerSpec::AttachedPlayer => {
            gaps.push(StepBeginGap::MissingStepPlayerAttachedPlayer);
        }
        StepBeginPlayerSpec::Controller(_) | StepBeginPlayerSpec::Owner => {}
    }
    if let Some(intervening) = &spec.intervening {
        collect_intervening_gaps(intervening, gaps);
    }
}

fn collect_intervening_gaps(spec: &StepBeginInterveningSpec, gaps: &mut Vec<StepBeginGap>) {
    match spec {
        StepBeginInterveningSpec::NativeIntervening(_) => {}
        StepBeginInterveningSpec::NativePublic(pub_cond) => {
            if let PublicCondition::QuantityAtLeast {
                quantity, minimum, ..
            } = pub_cond
            {
                if matches!(quantity.domain, QueryDomain::Graveyard { .. }) {
                    gaps.push(StepBeginGap::MissingGraveyardCountIntervening {
                        minimum: *minimum,
                    });
                    return;
                }
            }
            gaps.push(StepBeginGap::MissingInterveningPublicWrapper {
                condition_variant: public_condition_label(pub_cond),
            });
        }
        StepBeginInterveningSpec::Proposed(proposed) => match proposed {
            ProposedPublicCondition::HistoryCount { metric, .. } => {
                gaps.push(StepBeginGap::MissingTurnMetric {
                    metric: metric.clone(),
                });
            }
            ProposedPublicCondition::PublicFact {
                fact,
                amount,
                fact_parameter,
            } => {
                gaps.push(StepBeginGap::MissingPublicFact {
                    fact: fact.clone(),
                    amount: *amount,
                    fact_parameter: fact_parameter.clone(),
                });
            }
            ProposedPublicCondition::UpkeepParticipantHandCount {
                comparison,
                threshold,
            } => {
                gaps.push(StepBeginGap::MissingUpkeepParticipantHandCount {
                    comparison: *comparison,
                    threshold: *threshold,
                });
            }
            ProposedPublicCondition::SourceInZone { zone } => {
                gaps.push(StepBeginGap::MissingSourceMatchesQueryZone { zone: *zone });
            }
            ProposedPublicCondition::SourceBattlefieldState {
                tapped,
                enchanted,
                equipped,
            } => {
                gaps.push(StepBeginGap::MissingSourceMatchesQueryState {
                    tapped: *tapped,
                    enchanted: *enchanted,
                    equipped: *equipped,
                });
            }
            ProposedPublicCondition::All(children) | ProposedPublicCondition::Any(children) => {
                let mut child_gaps = Vec::new();
                for child in children {
                    collect_intervening_gaps(child, &mut child_gaps);
                }
                gaps.push(StepBeginGap::MissingCombinatorSupport {
                    combinator: if matches!(proposed, ProposedPublicCondition::All(_)) {
                        "all"
                    } else {
                        "any"
                    },
                    child_gaps,
                });
            }
        },
    }
}

fn public_condition_label(cond: &PublicCondition) -> &'static str {
    match cond {
        PublicCondition::ControllerCreatedTokenThisTurn => "ControllerCreatedTokenThisTurn",
        PublicCondition::ObjectMatches { .. } => "ObjectMatches",
        PublicCondition::QuantityAtLeast { .. } => "QuantityAtLeast",
        PublicCondition::QuantityAtMost { .. } => "QuantityAtMost",
        PublicCondition::SourceCounterAtLeast { .. } => "SourceCounterAtLeast",
        PublicCondition::SourceTotalCountersAtLeast { .. } => "SourceTotalCountersAtLeast",
        PublicCondition::ControllerControlsOwnCommander => "ControllerControlsOwnCommander",
        PublicCondition::ControllerTurn => "ControllerTurn",
        PublicCondition::OtherTurn => "OtherTurn",
        PublicCondition::OpponentPoisonAtLeast { .. } => "OpponentPoisonAtLeast",
        PublicCondition::ControllerHasCitysBlessing => "ControllerHasCitysBlessing",
        PublicCondition::SourceEnteredThisTurn => "SourceEnteredThisTurn",
        PublicCondition::ControllerIsMonarch => "ControllerIsMonarch",
        PublicCondition::ControllerLifeAtLeast { .. } => "ControllerLifeAtLeast",
        PublicCondition::ControllerLifeAtMost { .. } => "ControllerLifeAtMost",
        PublicCondition::OpponentLifeAtMost { .. } => "OpponentLifeAtMost",
        PublicCondition::All { .. } => "All",
        PublicCondition::Any { .. } => "Any",
    }
}

// ---------------------------------------------------------------------------
// Unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn make_ability(zone: &str, cond: Value) -> AbilityIR {
        AbilityIR {
            key: "k".into(),
            ability_id: "trigger:front:n1".into(),
            face_id: None,
            event: "step.begin".into(),
            active_zone: zone.into(),
            destination: None,
            trust_level: "trusted".into(),
            requires_arbiter: false,
            coverage: Vec::new(),
            capability_dependencies: Vec::new(),
            effects: Vec::new(),
            modes: Vec::new(),
            handlers: Vec::new(),
            target_schema: None,
            cost_schema: None,
            event_condition: Some(cond),
            trigger_limit: None,
            provenance: json!({}),
        }
    }

    fn fpsc_wrap(step: &str, player_clause: Value, inner: Value) -> Value {
        json!({
            "all": [
                { "field": "step", "op": "eq", "value": step },
                player_clause,
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": inner
                }
            ]
        })
    }

    fn with_ctx(schema_version: u16, f: impl FnOnce(&LoweringContext<'_>)) {
        let rec = CardRecord::default();
        let prog = CardProgram::default();
        let ctx = LoweringContext::new(&rec, &prog, schema_version);
        f(&ctx);
    }

    #[test]
    fn non_step_begin_returns_not_applicable() {
        with_ctx(6, |ctx| {
            let mut ab = make_ability("battlefield", json!({"field": "step", "op": "eq", "value": "upkeep"}));
            ab.event = "spell.cast".into();
            assert_eq!(
                classify_step_begin_w8(ctx, &ab),
                StepBeginClassification::NotApplicable
            );
        });
    }

    #[test]
    fn rejects_schema_below_v6() {
        with_ctx(5, |ctx| {
            let ab = make_ability(
                "battlefield",
                fpsc_wrap(
                    "upkeep",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({"kind": "controller_is_monarch", "amount": null, "counter_name": null, "schema_version": 1}),
                ),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &ab),
                StepBeginClassification::Rejected(_)
            ));
        });
    }

    #[test]
    fn classifies_public_fact_envelopes() {
        let facts: &[(&str, i32, Option<&str>)] = &[
            ("controller_life_gained_this_turn", 3, None),
            ("any_creature_died_this_turn", 1, None),
            ("controller_permanent_left_this_turn", 1, None),
            ("controller_attacked_this_turn", 1, None),
            ("controller_controls_own_commander", 1, None),
            ("opponent_lost_life_this_turn", 1, None),
            ("controller_nonland_permanents_entered_this_turn", 2, None),
            ("opponent_has_greater_metric", 1, Some("land_count")),
        ];
        with_ctx(6, |ctx| {
            for &(fact, amount, param) in facts {
                let ab = make_ability(
                    "battlefield",
                    fpsc_wrap(
                        "end_step",
                        json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                        json!({
                            "kind": "public_fact_at_least",
                            "amount": amount,
                            "counter_name": null,
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 4,
                            "fact": fact,
                            "fact_parameter": param,
                        }),
                    ),
                );
                let result = classify_step_begin_w8(ctx, &ab);
                assert!(
                    matches!(result, StepBeginClassification::PendingNativeExtension { .. }),
                    "expected PendingNativeExtension for fact={fact}, got {result:?}"
                );
            }
        });
    }

    #[test]
    fn classifies_attached_permanent_controller_and_attached_player() {
        with_ctx(6, |ctx| {
            for (req_type, expected) in [
                ("land", Some(CardType::Land)),
                ("creature", Some(CardType::Creature)),
                ("enchantment", Some(CardType::Enchantment)),
                ("permanent", None),
            ] {
                let ab = make_ability(
                    "battlefield",
                    json!({
                        "all": [
                            { "field": "step", "op": "eq", "value": "upkeep" },
                            {
                                "field": "source_attachment_controller",
                                "op": "eq",
                                "required_type": req_type,
                                "value": "$context.player"
                            }
                        ]
                    }),
                );
                match classify_step_begin_w8(ctx, &ab) {
                    StepBeginClassification::PendingNativeExtension { spec, gaps } => {
                        assert_eq!(
                            spec.player,
                            StepBeginPlayerSpec::AttachedPermanentController {
                                required_type: expected
                            }
                        );
                        assert_eq!(
                            gaps,
                            vec![StepBeginGap::MissingStepPlayerAttachedPermanentController {
                                required_type: expected
                            }]
                        );
                    }
                    other => panic!("unexpected classification: {other:?}"),
                }
            }
        });
    }

    #[test]
    fn classifies_history_count_sv8_variants() {
        with_ctx(6, |ctx| {
            let ab = make_ability(
                "battlefield",
                fpsc_wrap(
                    "end_step",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "history_count_at_least",
                        "amount": 1,
                        "counter_name": null,
                        "schema_version": 8,
                        "history_query": {
                            "event": "card_discarded",
                            "excluded_types": [],
                            "reduction": "count",
                            "relation": "opponents",
                            "schema_version": 1,
                            "types_all": [],
                            "types_any": []
                        }
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &ab) {
                StepBeginClassification::PendingNativeExtension { gaps, .. } => {
                    assert!(matches!(
                        gaps.as_slice(),
                        [StepBeginGap::MissingTurnMetric {
                            metric: ProposedTurnMetric::CardDiscarded {
                                scope: ZoneScope::Opponent
                            }
                        }]
                    ));
                }
                other => panic!("unexpected classification: {other:?}"),
            }
        });
    }

    #[test]
    fn classifies_source_matches_query_non_battlefield_and_state() {
        with_ctx(6, |ctx| {
            let cmd = make_ability(
                "command",
                fpsc_wrap(
                    "upkeep",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "source_matches_query",
                        "amount": null,
                        "counter_name": null,
                        "quantity": null,
                        "schema_version": 2,
                        "predicate": { "zones": ["command"] }
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &cmd) {
                StepBeginClassification::PendingNativeExtension { gaps, .. } => {
                    assert!(gaps.contains(&StepBeginGap::MissingSourceRosterCommand));
                    assert!(gaps.contains(&StepBeginGap::MissingSourceMatchesQueryZone {
                        zone: Zone::Command
                    }));
                }
                other => panic!("unexpected classification: {other:?}"),
            }

            let tapped = make_ability(
                "battlefield",
                fpsc_wrap(
                    "end_step",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "source_matches_query",
                        "amount": null,
                        "counter_name": null,
                        "quantity": null,
                        "schema_version": 2,
                        "predicate": {
                            "zones": ["battlefield"],
                            "state_predicate": { "tapped": true }
                        }
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &tapped) {
                StepBeginClassification::PendingNativeExtension { gaps, .. } => {
                    assert_eq!(
                        gaps,
                        vec![StepBeginGap::MissingInterveningPublicWrapper {
                            condition_variant: "ObjectMatches"
                        }]
                    );
                }
                other => panic!("unexpected classification: {other:?}"),
            }
        });
    }

    #[test]
    fn classifies_upkeep_hand_monarch_noncreature_and_combinators() {
        with_ctx(6, |ctx| {
            let hand = make_ability(
                "battlefield",
                fpsc_wrap(
                    "upkeep",
                    json!({"field": "player", "op": "ne", "value": "$source.controller"}),
                    json!({
                        "kind": "upkeep_participant_hand_count",
                        "comparison": "at_most",
                        "schema_version": 1,
                        "threshold": 1
                    }),
                ),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &hand),
                StepBeginClassification::PendingNativeExtension { .. }
            ));

            let monarch = make_ability(
                "battlefield",
                fpsc_wrap(
                    "end_step",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "controller_is_monarch",
                        "amount": null,
                        "counter_name": null,
                        "schema_version": 1
                    }),
                ),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &monarch),
                StepBeginClassification::PendingNativeExtension { .. }
            ));

            let noncreature = make_ability(
                "battlefield",
                fpsc_wrap(
                    "end_step",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "controller_noncreature_spell_cast_count_at_least",
                        "amount": 1,
                        "counter_name": null,
                        "schema_version": 1
                    }),
                ),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &noncreature),
                StepBeginClassification::PendingNativeExtension { .. }
            ));

            let combo = make_ability(
                "battlefield",
                fpsc_wrap(
                    "end_step",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "all",
                        "amount": null,
                        "counter_name": null,
                        "schema_version": 6,
                        "terms": [
                            { "kind": "controller_life_at_least", "amount": 1, "counter_name": null, "schema_version": 1 },
                            { "kind": "controller_life_at_most", "amount": 1, "counter_name": null, "schema_version": 1 }
                        ]
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &combo) {
                StepBeginClassification::PendingNativeExtension { gaps, .. } => {
                    assert!(matches!(
                        gaps.as_slice(),
                        [StepBeginGap::MissingCombinatorSupport { combinator: "all", .. }]
                    ));
                }
                other => panic!("unexpected classification: {other:?}"),
            }
        });
    }

    #[test]
    fn rejects_bool_for_int_and_empty_combinator() {
        with_ctx(6, |ctx| {
            let bad_int = make_ability(
                "battlefield",
                fpsc_wrap(
                    "upkeep",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "upkeep_participant_hand_count",
                        "comparison": "at_most",
                        "schema_version": 1,
                        "threshold": true
                    }),
                ),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &bad_int),
                StepBeginClassification::Rejected(_)
            ));

            let empty_combo = make_ability(
                "battlefield",
                fpsc_wrap(
                    "end_step",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "any",
                        "amount": null,
                        "counter_name": null,
                        "schema_version": 6,
                        "terms": []
                    }),
                ),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &empty_combo),
                StepBeginClassification::Rejected(_)
            ));
        });
    }
}
