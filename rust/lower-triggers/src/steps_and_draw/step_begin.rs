//! Wave 8 Batch 2C (`w8_trig_step_begin`) additive `step.begin` trigger lowering & gap classifier.
//!
//! Targets `step.begin` envelopes under schema-v6+ (`lowering/triggers.rs` ->
//! `unsupported step.begin trigger envelope`).
//! Never drops clauses, never weakens schema-v6 gating, never fabricates missing runtime variants.
//!
//! Phase 6 updates:
//! - Recursively flattens nested `{"all": [...]}` conjunction wrappers emitted by the corpus.
//! - Lowers `SourceRoster::Command` (with `limit.is_none()`) directly to native `Subscription`.
//! - Promotes `PublicCondition::All` / `PublicCondition::Any` when every child lowers natively.
//! - Maps lossless `TurnMetric` variants (`LifeGained`, `LifeLost`, `SpellsCast`,
//!   `NoncreatureSpellsCast`, `InstantOrSorcerySpellsCast`, `CardsDrawn`, `CreaturesDied`,
//!   `PermanentsLeft`, `PermanentsEntered`, `CardsArrivedGraveyard`) and public facts
//!   (`controller_controls_own_commander`, `controller_tokens_created_this_turn`) directly into
//!   `InterveningCondition::Public`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};
use std::fmt;

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_nonempty_str,
    exact_str, exact_str_list, exact_u32, keyword_from_name,
};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::{parse_card_type, parse_zone};
use np_lower_queries::quantities::{lower_public_condition, lower_public_query};
use np_lower_queries::predicates::public_state::{AggregateControllerRelation, NumericCharacteristicKind, PowerAggregateReduction, parse_public_power_aggregate_at_least};
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use np_card_program::artifacts::quantity::{
    ConditionSubject, EffectiveStat, HandCountComparison, MAX_PUBLIC_CONDITION_CHILDREN,
    MAX_PUBLIC_CONDITION_DEPTH, PowerAggregateReduction as NativePowerAggregateReduction,
    PreviousTurnSpellMode, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    TurnMetric, ZoneScope,
};
use np_card_program::artifacts::trigger::{PlayerRelation, TriggerEvent};
use np_card_program::artifacts::{AbilityKind, CardType, ManaColor};
use np_card_program::event_spec::{
    Cardinality, InterveningCondition, SourceRoster, StepPlayer, SubjectRelation,
    Subscription, Timing, UsageLimit,
};
use np_game_types::turn::Step;
use np_game_types::object::SiegeMode;
use np_game_types::object::Zone;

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
const HISTORY_QUERY_KEYS_WITH_ORIGIN: &[&str] = &[
    "event",
    "excluded_types",
    "origin",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];
const HISTORY_QUERY_KEYS_WITH_EXCLUDED_ORIGIN: &[&str] = &[
    "event",
    "excluded_origin",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];
const PREVIOUS_TURN_SPELL_KEYS: &[&str] = &["field", "mode", "op", "value"];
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
const FPSC_TOTAL_TOUGHNESS_KEYS: &[&str] = &["kind", "minimum", "schema_version"];
const FPSC_SOURCE_DAMAGE_OPP_KEYS: &[&str] = &["kind", "require_combat", "schema_version"];
const FPSC_CREATURE_KEYWORD_ABSENCE_KEYS: &[&str] = &["keyword", "kind", "schema_version"];
const HISTORY_QUERY_KEYS_WITH_SOURCE_ONLY: &[&str] = &[
    "event",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "source_only",
    "types_all",
    "types_any",
];
const HISTORY_QUERY_KEYS_WITH_CREATURE_SUBTYPE_DIED: &[&str] = &[
    "creature_subtype",
    "event",
    "exclude_source",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "token",
    "types_all",
    "types_any",
];
const HISTORY_QUERY_KEYS_WITH_CREATURE_SUBTYPE_ENTERED: &[&str] = &[
    "creature_subtype",
    "event",
    "exclude_source",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];
const HISTORY_QUERY_KEYS_WITH_ARTIFACT_SUBTYPE: &[&str] = &[
    "artifact_subtype",
    "event",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];
const OP_AND_KEYS: &[&str] = &["conditions", "op"];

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
pub(crate) enum StepBeginComparison {
    AtLeast,
    AtMost,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum StepBeginSourceRoster {
    Battlefield,
    Graveyard,
    Command,
}

impl StepBeginSourceRoster {
    fn as_native(self) -> SourceRoster {
        match self {
            Self::Battlefield => SourceRoster::Battlefield,
            Self::Graveyard => SourceRoster::Graveyard,
            Self::Command => SourceRoster::Command,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum StepBeginPlayerSpec {
    Controller(PlayerRelation),
    Owner,
    /// `source_attachment_controller == $context.player` (e.g. Cursed Land, Unstable Mutation, Feedback).
    AttachedPermanentController {
        required_type: Option<CardType>,
    },
    /// `source_attached_player == $context.player` (e.g. Shadow of the Second Sun).
    AttachedPlayer,
    /// `linked_entry_opponent_is_event_player` (e.g. The Rack, Black Vise).
    ChosenOpponent,
}

impl StepBeginPlayerSpec {
    pub(crate) fn as_native(self) -> Option<StepPlayer> {
        match self {
            Self::Controller(rel) => Some(StepPlayer::Controller(rel)),
            Self::Owner => Some(StepPlayer::Owner),
            Self::AttachedPermanentController { required_type } => {
                Some(StepPlayer::AttachedPermanentController { required_type })
            }
            Self::AttachedPlayer => Some(StepPlayer::AttachedPlayer),
            Self::ChosenOpponent => Some(StepPlayer::ChosenOpponent),
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum ProposedTurnMetric {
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
pub(crate) enum ProposedPublicCondition {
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
pub(crate) enum StepBeginInterveningSpec {
    /// Already representable on `events::InterveningCondition` today.
    NativeIntervening(InterveningCondition),
    /// Already lowered by `quantities::lower_public_condition`, pending `InterveningCondition::Public`.
    NativePublic(PublicCondition),
    /// Parsed and validated, pending an additive variant in `artifacts::quantity` / `events`.
    Proposed(ProposedPublicCondition),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct StepBeginSpec {
    pub(crate) source: StepBeginSourceRoster,
    pub(crate) step: Step,
    pub(crate) extra_steps: Option<Vec<Step>>,
    pub(crate) player: StepBeginPlayerSpec,
    pub(crate) only_first_postcombat_main: bool,
    pub(crate) limit: Option<UsageLimit>,
    pub(crate) intervening: Option<StepBeginInterveningSpec>,
}

// ---------------------------------------------------------------------------
// Typed gap descriptors (fail-closed, zero silent clause dropping)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum StepBeginGap {
    MissingCommandStepLimitSupport,
    MissingStepPlayerAttachedPlayer,
    MissingTurnMetric {
        metric: ProposedTurnMetric,
    },
    MissingPublicFact {
        fact: String,
        amount: i32,
        fact_parameter: Option<String>,
    },
    MissingSourceMatchesQueryZone {
        zone: Zone,
    },
    MissingSourceMatchesQueryState {
        tapped: Option<bool>,
        enchanted: Option<bool>,
        equipped: Option<bool>,
    },
    MissingCombinatorSupport {
        combinator: &'static str,
        child_gaps: Vec<StepBeginGap>,
    },
    MissingGraveyardNonOwnerUpkeepSupport,
    MissingGraveyardStepLimitSupport,
}

impl fmt::Display for StepBeginGap {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::MissingCommandStepLimitSupport => {
                write!(
                    f,
                    "step.begin from command zone does not currently support trigger_limit"
                )
            }
            Self::MissingStepPlayerAttachedPlayer => {
                write!(f, "step.begin requires StepPlayer::AttachedPlayer")
            }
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
pub(crate) enum StepBeginClassification {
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

/// Strictly classify one `step.begin` ability IR under schema-v6 rules.
pub(crate) fn classify_step_begin_w8(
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

    match parse_multi_event_step_begin(ctx.schema_version, source, limit, condition) {
        Ok(Some(event)) => {
            return StepBeginClassification::Lowered(AbilityKind::Triggered { event });
        }
        Ok(None) => {}
        Err(err) => return StepBeginClassification::Rejected(err),
    }

    let spec = match parse_step_begin_spec(ctx.schema_version, source, limit, condition) {
        Ok(Some(spec)) => spec,
        Ok(None) => return StepBeginClassification::NotApplicable,
        Err(err) => return StepBeginClassification::Rejected(err),
    };

    let mut gaps = Vec::new();
    collect_spec_gaps(&spec, &mut gaps);
    if gaps.is_empty() {
        let native_source = spec.source.as_native();
        let Some(native_player) = spec.player.as_native() else {
            return StepBeginClassification::PendingNativeExtension { spec, gaps };
        };
        let native_intervening = match &spec.intervening {
            None => None,
            Some(StepBeginInterveningSpec::NativeIntervening(cond)) => Some(cond.clone()),
            Some(StepBeginInterveningSpec::NativePublic(cond)) => Some(
                InterveningCondition::Public {
                    condition: cond.clone(),
                },
            ),
            Some(_) => {
                return StepBeginClassification::Rejected(LoweringError::native(
                    "internal error: non-native intervening condition produced zero gaps",
                ));
            }
        };
        if let Some(steps) = &spec.extra_steps {
            let mut subs = Vec::with_capacity(steps.len());
            for &step in steps {
                let sub = Subscription {
                    source: native_source,
                    timing: Timing::Step {
                        step,
                        player: native_player,
                        only_first_postcombat_main: spec.only_first_postcombat_main,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: spec.limit,
                    intervening: native_intervening.clone(),
                };
                if let Err(err) = sub.validate() {
                    return StepBeginClassification::Rejected(LoweringError::native(
                        err.to_string(),
                    ));
                }
                subs.push(sub);
            }
            let event = TriggerEvent::Subscriptions(subs);
            if !event.is_closed() {
                return StepBeginClassification::Rejected(LoweringError::native(
                    "multi-phase step.begin subscription failed is_closed validation",
                ));
            }
            return StepBeginClassification::Lowered(AbilityKind::Triggered { event });
        }
        let subscription = Subscription {
            source: native_source,
            timing: Timing::Step {
                step: spec.step,
                player: native_player,
                only_first_postcombat_main: spec.only_first_postcombat_main,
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
    let mut out = Vec::new();
    flatten_conjuncts(node, &mut out)?;
    Ok(out)
}

fn flatten_conjuncts<'a>(node: &'a Value, out: &mut Vec<&'a Value>) -> LoweringResult<()> {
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
                for item in items {
                    flatten_conjuncts(item, out)?;
                }
                return Ok(());
            }
        }
        if map_has_exact_keys(map, OP_AND_KEYS)
            && map.get("op").and_then(Value::as_str) == Some("and")
        {
            let items = map["conditions"].as_array().ok_or_else(|| {
                LoweringError::native("step.begin `and` conditions must be an array")
            })?;
            if items.is_empty() {
                return Err(LoweringError::native(
                    "step.begin `and` conditions cannot be empty",
                ));
            }
            for item in items {
                flatten_conjuncts(item, out)?;
            }
            return Ok(());
        }
    }
    out.push(node);
    Ok(())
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


fn parse_multi_event_step_begin(
    schema_version: u16,
    source: StepBeginSourceRoster,
    limit: Option<UsageLimit>,
    condition: &Value,
) -> LoweringResult<Option<TriggerEvent>> {
    let Some(map) = condition.as_object() else {
        return Ok(None);
    };
    if !map_has_exact_keys(map, &["event_subscriptions"]) {
        return Ok(None);
    }
    let entries = map["event_subscriptions"].as_array().ok_or_else(|| {
        LoweringError::native("step.begin event_subscriptions must be an array")
    })?;
    if entries.len() != 2 {
        return Err(LoweringError::native(
            "step.begin event_subscriptions requires exactly 2 branches",
        ));
    }
    let mut step_sub: Option<Subscription> = None;
    let mut spell_sub: Option<Subscription> = None;
    for entry in entries {
        let entry_map = entry.as_object().ok_or_else(|| {
            LoweringError::native("step.begin event_subscriptions entry must be an object")
        })?;
        if !map_has_exact_keys(entry_map, &["event", "condition"]) {
            return Err(LoweringError::native(
                "step.begin event_subscriptions entry requires exact keys `event`, `condition`",
            ));
        }
        let ev = exact_str(&entry_map["event"], "event_subscriptions.event")?;
        let entry_cond = &entry_map["condition"];
        match ev {
            "step.begin" => {
                if step_sub.is_some() {
                    return Err(LoweringError::native(
                        "duplicate step.begin branch in event_subscriptions",
                    ));
                }
                let Some(spec) =
                    parse_step_begin_spec(schema_version, source, limit, entry_cond)?
                else {
                    return Err(LoweringError::native(
                        "unsupported step.begin branch in event_subscriptions",
                    ));
                };
                if spec.extra_steps.is_some() {
                    return Err(LoweringError::native(
                        "multi-phase step.begin branch is not supported inside event_subscriptions",
                    ));
                }
                let mut gaps = Vec::new();
                collect_spec_gaps(&spec, &mut gaps);
                if !gaps.is_empty() {
                    return Err(LoweringError::native(
                        "step.begin branch in event_subscriptions has unresolved gaps",
                    ));
                }
                let Some(native_player) = spec.player.as_native() else {
                    return Err(LoweringError::native(
                        "step.begin branch in event_subscriptions requires native StepPlayer",
                    ));
                };
                let native_intervening = match &spec.intervening {
                    None => None,
                    Some(StepBeginInterveningSpec::NativeIntervening(cond)) => {
                        Some(cond.clone())
                    }
                    Some(StepBeginInterveningSpec::NativePublic(cond)) => Some(
                        InterveningCondition::Public {
                            condition: cond.clone(),
                        },
                    ),
                    Some(_) => {
                        return Err(LoweringError::native(
                            "step.begin branch in event_subscriptions has non-native intervening condition",
                        ));
                    }
                };
                let sub = Subscription {
                    source: spec.source.as_native(),
                    timing: Timing::Step {
                        step: spec.step,
                        player: native_player,
                        only_first_postcombat_main: spec.only_first_postcombat_main,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: spec.limit,
                    intervening: native_intervening,
                };
                sub.validate()
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                step_sub = Some(sub);
            }
            "spell.cast" => {
                if spell_sub.is_some() {
                    return Err(LoweringError::native(
                        "duplicate spell.cast branch in event_subscriptions",
                    ));
                }
                spell_sub = Some(parse_spell_cast_branch_for_step_multi(
                    source,
                    limit,
                    entry_cond,
                )?);
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported event `{other}` in step.begin event_subscriptions"
                )));
            }
        }
    }
    let (Some(step_sub), Some(spell_sub)) = (step_sub, spell_sub) else {
        return Err(LoweringError::native(
            "step.begin event_subscriptions requires one step.begin and one spell.cast branch",
        ));
    };
    let event = TriggerEvent::Subscriptions(vec![step_sub, spell_sub]);
    if !event.is_closed() {
        return Err(LoweringError::native(
            "step.begin event_subscriptions failed TriggerEvent::is_closed validation",
        ));
    }
    Ok(Some(event))
}

fn parse_spell_cast_branch_for_step_multi(
    source: StepBeginSourceRoster,
    limit: Option<UsageLimit>,
    condition: &Value,
) -> LoweringResult<Subscription> {
    let clauses = extract_conjuncts(condition)?;
    let mut controller: Option<ControllerRelation> = None;
    let mut colors_any: Option<Vec<ManaColor>> = None;
    for clause in clauses {
        let map = clause.as_object().ok_or_else(|| {
            LoweringError::native("spell.cast branch clause must be a JSON object")
        })?;
        if !map_has_exact_keys(map, &["field", "op", "value"]) {
            return Err(LoweringError::native(
                "spell.cast branch clause has unexpected keys",
            ));
        }
        let field = exact_str(&map["field"], "spell_cast.field")?;
        let op = exact_str(&map["op"], "spell_cast.op")?;
        match (field, op) {
            ("controller", "eq") => {
                if controller.is_some() {
                    return Err(LoweringError::native(
                        "duplicate controller clause in spell.cast branch",
                    ));
                }
                let val = exact_str(&map["value"], "spell_cast.controller.value")?;
                if matches!(val, "$source.controller" | "$controller") {
                    controller = Some(ControllerRelation::ContextController);
                } else {
                    return Err(LoweringError::native(format!(
                        "unsupported spell.cast controller value `{val}`"
                    )));
                }
            }
            ("controller", "ne") => {
                if controller.is_some() {
                    return Err(LoweringError::native(
                        "duplicate controller clause in spell.cast branch",
                    ));
                }
                let val = exact_str(&map["value"], "spell_cast.controller.value")?;
                if matches!(val, "$source.controller" | "$controller") {
                    controller = Some(ControllerRelation::Opponent);
                } else {
                    return Err(LoweringError::native(format!(
                        "unsupported spell.cast controller value `{val}`"
                    )));
                }
            }
            ("colors", "contains_any") => {
                if colors_any.is_some() {
                    return Err(LoweringError::native(
                        "duplicate colors clause in spell.cast branch",
                    ));
                }
                let raw_colors = exact_str_list(&map["value"], "spell_cast.colors")?;
                if raw_colors.is_empty() {
                    return Err(LoweringError::native(
                        "spell.cast colors contains_any cannot be empty",
                    ));
                }
                let mut parsed = Vec::with_capacity(raw_colors.len());
                for raw in raw_colors {
                    let color = match raw {
                        "W" => ManaColor::White,
                        "U" => ManaColor::Blue,
                        "B" => ManaColor::Black,
                        "R" => ManaColor::Red,
                        "G" => ManaColor::Green,
                        other => {
                            return Err(LoweringError::native(format!(
                                "unsupported spell.cast color `{other}`"
                            )));
                        }
                    };
                    if parsed.contains(&color) {
                        return Err(LoweringError::native(format!(
                            "duplicate spell.cast color `{raw}`"
                        )));
                    }
                    parsed.push(color);
                }
                colors_any = Some(parsed);
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported spell.cast branch clause ({field}, {op})"
                )));
            }
        }
    }
    let controller = controller.ok_or_else(|| {
        LoweringError::native("spell.cast branch missing controller clause")
    })?;
    let colors_any = colors_any.ok_or_else(|| {
        LoweringError::native("spell.cast branch missing colors clause")
    })?;
    let sub = Subscription {
        source: source.as_native(),
        timing: Timing::SpellCast {
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                controller,
                colors_any,
                ..ObjectPredicate::default()
            },
            from_zone: None,
            exclude_from_zone: None,
            qualified_spell_cast_number: None,
            creature_target_controllers: false,
            kicked: false,
            matches_source_chosen_color: false,
            creature_target_controlled_by_source: false,
            increment_paid_mana_exceeds_source_size: false,
            zero_mana_spent: false,
            no_colored_mana_spent: false,
            paid_with_treasure_mana: false,
            own_turn: false,
            off_turn: false,
            phases: Vec::new(),
            matches_source_chosen_creature_type: false,
            has_adventure: false,
            min_mana_spent: None,
            qualified_spell_cast_number_ne: None,
            cast_mana_value_matches_source_counter: None,
            cast_mana_value_exceeds_source_controller_experience: false,
            opposing_noncreature_cast_below_source_power: false,
            cast_paid_mana_exceeds_source_power: false,
            source_attacking_at_controller_cast: false,
            controller_cast_creature_spell_power_min: None,
            has_x_cost: false,
            caster_x_cost_spell_number: None,
        },
        cardinality: Cardinality::EachMember,
        limit,
        intervening: None,
    };
    sub.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(sub)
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
    let mut multi_phases: Option<Vec<Step>> = None;
    let mut only_first_postcombat_main = false;
    let mut require_opponent_end_step = false;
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
                    return Err(LoweringError::native(
                        "duplicate `step` clause on step.begin",
                    ));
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
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "step.begin `phase` clause has unexpected keys",
                    ));
                }
                let op = exact_str(&map["op"], "phase.op")?;
                match op {
                    "eq" => {
                        let name = exact_str(&map["value"], "phase.value")?;
                        if phase_step.is_some() || multi_phases.is_some() {
                            return Err(LoweringError::native(
                                "duplicate `phase` clause on step.begin",
                            ));
                        }
                        phase_step = Some(parse_phase_step_name(name).ok_or_else(|| {
                            LoweringError::native(format!(
                                "unsupported step.begin phase `{name}`"
                            ))
                        })?);
                    }
                    "in" => {
                        if phase_step.is_some() || multi_phases.is_some() {
                            return Err(LoweringError::native(
                                "duplicate `phase` clause on step.begin",
                            ));
                        }
                        let names = exact_str_list(&map["value"], "phase.value")?;
                        if names.is_empty() {
                            return Err(LoweringError::native(
                                "step.begin `phase` `in` list cannot be empty",
                            ));
                        }
                        let mut steps = Vec::with_capacity(names.len());
                        for name in names {
                            let step = parse_phase_step_name(name).ok_or_else(|| {
                                LoweringError::native(format!(
                                    "unsupported step.begin phase `{name}`"
                                ))
                            })?;
                            if steps.contains(&step) {
                                return Err(LoweringError::native(format!(
                                    "duplicate step.begin phase `{name}`"
                                )));
                            }
                            steps.push(step);
                        }
                        if steps.len() == 1 {
                            phase_step = Some(steps[0]);
                        } else {
                            multi_phases = Some(steps);
                        }
                    }
                    _ => {
                        return Err(LoweringError::native(
                            "step.begin `phase` clause must use op `eq` or `in`",
                        ));
                    }
                }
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
                    ("eq", "$source.controller") | ("eq", "$controller") => {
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
                    ("eq", "$source.controller") | ("eq", "$controller") => {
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
            "linked_entry_opponent_is_event_player" => {
                if player.is_some() {
                    return Err(LoweringError::native(
                        "duplicate linked entry opponent clause on step.begin",
                    ));
                }
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "linked_entry_opponent_is_event_player clause has unexpected keys",
                    ));
                }
                if exact_str(&map["op"], "linked_entry_opponent_is_event_player.op")?
                    != "truthy"
                {
                    return Err(LoweringError::native(
                        "linked_entry_opponent_is_event_player must use op `truthy`",
                    ));
                }
                if !exact_bool(&map["value"], "linked_entry_opponent_is_event_player.value")? {
                    return Err(LoweringError::native(
                        "linked_entry_opponent_is_event_player.value must be literal `true`",
                    ));
                }
                player = Some(StepBeginPlayerSpec::ChosenOpponent);
            }
            "no_current_monarch" => {
                if intervening.is_some() {
                    return Err(LoweringError::native(
                        "step.begin carries multiple intervening condition clauses",
                    ));
                }
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "no_current_monarch clause has unexpected keys",
                    ));
                }
                if exact_str(&map["op"], "no_current_monarch.op")? != "eq" {
                    return Err(LoweringError::native(
                        "no_current_monarch must use op `eq`",
                    ));
                }
                if !exact_bool(&map["value"], "no_current_monarch.value")? {
                    return Err(LoweringError::native(
                        "no_current_monarch.value must be literal `true`",
                    ));
                }
                intervening = Some(StepBeginInterveningSpec::NativePublic(
                    PublicCondition::NoCurrentMonarch,
                ));
            }
            "opposing_end_step_permanent_advantage_v1" => {
                if intervening.is_some() {
                    return Err(LoweringError::native(
                        "step.begin carries multiple intervening condition clauses",
                    ));
                }
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "opposing_end_step_permanent_advantage_v1 clause has unexpected keys",
                    ));
                }
                if exact_str(&map["op"], "opposing_end_step_permanent_advantage_v1.op")?
                    != "eq"
                {
                    return Err(LoweringError::native(
                        "opposing_end_step_permanent_advantage_v1 must use op `eq`",
                    ));
                }
                let metric = exact_str(
                    &map["value"],
                    "opposing_end_step_permanent_advantage_v1.value",
                )?;
                let card_type = match metric {
                    "creature_count" => CardType::Creature,
                    "land_count" => CardType::Land,
                    other => {
                        return Err(LoweringError::native(format!(
                            "unsupported opposing_end_step_permanent_advantage_v1 metric `{other}`"
                        )));
                    }
                };
                require_opponent_end_step = true;
                intervening = Some(StepBeginInterveningSpec::NativePublic(
                    PublicCondition::ActivePlayerControlsMoreOfTypeThanController { card_type },
                ));
            }
            "source_annotation.chosen_faction" => {
                if intervening.is_some() {
                    return Err(LoweringError::native(
                        "step.begin carries multiple intervening condition clauses",
                    ));
                }
                if source != StepBeginSourceRoster::Battlefield {
                    return Err(LoweringError::native(
                        "source_annotation.chosen_faction requires active_zone `battlefield`",
                    ));
                }
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "source_annotation.chosen_faction clause has unexpected keys",
                    ));
                }
                if exact_str(&map["op"], "source_annotation.chosen_faction.op")? != "eq" {
                    return Err(LoweringError::native(
                        "source_annotation.chosen_faction must use op `eq`",
                    ));
                }
                let mode = match exact_str(
                    &map["value"],
                    "source_annotation.chosen_faction.value",
                )? {
                    "Khans" => SiegeMode::Khans,
                    "Dragons" => SiegeMode::Dragons,
                    other => {
                        return Err(LoweringError::native(format!(
                            "unsupported source_annotation.chosen_faction value `{other}`"
                        )));
                    }
                };
                intervening = Some(StepBeginInterveningSpec::NativePublic(
                    PublicCondition::SourceSiegeModeEquals { mode },
                ));
            }
            "fixed_public_state_condition" => {
                if intervening.is_some() {
                    return Err(LoweringError::native(
                        "step.begin carries multiple fixed_public_state_condition clauses",
                    ));
                }
                intervening = Some(parse_fixed_public_state_wrapper(schema_version, map, 0)?);
            }
            "controller_is_active_monarch" => {
                if intervening.is_some() {
                    return Err(LoweringError::native(
                        "step.begin carries multiple intervening condition clauses",
                    ));
                }
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "controller_is_active_monarch clause has unexpected keys",
                    ));
                }
                if exact_str(&map["op"], "controller_is_active_monarch.op")? != "eq" {
                    return Err(LoweringError::native(
                        "controller_is_active_monarch must use op `eq`",
                    ));
                }
                if !exact_bool(&map["value"], "controller_is_active_monarch.value")? {
                    return Err(LoweringError::native(
                        "controller_is_active_monarch.value must be literal `true`",
                    ));
                }
                intervening = Some(StepBeginInterveningSpec::NativePublic(
                    PublicCondition::ControllerIsMonarch,
                ));
            }
            "opposing_active_monarch" => {
                if intervening.is_some() {
                    return Err(LoweringError::native(
                        "step.begin carries multiple intervening condition clauses",
                    ));
                }
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "opposing_active_monarch clause has unexpected keys",
                    ));
                }
                if exact_str(&map["op"], "opposing_active_monarch.op")? != "eq" {
                    return Err(LoweringError::native(
                        "opposing_active_monarch must use op `eq`",
                    ));
                }
                if !exact_bool(&map["value"], "opposing_active_monarch.value")? {
                    return Err(LoweringError::native(
                        "opposing_active_monarch.value must be literal `true`",
                    ));
                }
                intervening = Some(StepBeginInterveningSpec::NativePublic(
                    PublicCondition::OpponentIsMonarch,
                ));
            }
            "later_than_second_main_phase" => {
                if only_first_postcombat_main {
                    return Err(LoweringError::native(
                        "duplicate `later_than_second_main_phase` clause on step.begin",
                    ));
                }
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "later_than_second_main_phase clause has unexpected keys",
                    ));
                }
                if exact_str(&map["op"], "later_than_second_main_phase.op")? != "ne" {
                    return Err(LoweringError::native(
                        "later_than_second_main_phase must use op `ne`",
                    ));
                }
                if !exact_bool(&map["value"], "later_than_second_main_phase.value")? {
                    return Err(LoweringError::native(
                        "later_than_second_main_phase.value must be literal `true`",
                    ));
                }
                only_first_postcombat_main = true;
            }
            "previous_turn_spell_transform_condition" => {
                if intervening.is_some() {
                    return Err(LoweringError::native(
                        "step.begin carries multiple intervening condition clauses",
                    ));
                }
                if !map_has_exact_keys(map, PREVIOUS_TURN_SPELL_KEYS) {
                    return Err(LoweringError::native(
                        "previous_turn_spell_transform_condition clause has unexpected keys",
                    ));
                }
                if exact_str(&map["op"], "previous_turn_spell_transform_condition.op")? != "eq" {
                    return Err(LoweringError::native(
                        "previous_turn_spell_transform_condition must use op `eq`",
                    ));
                }
                if !exact_bool(&map["value"], "previous_turn_spell_transform_condition.value")? {
                    return Err(LoweringError::native(
                        "previous_turn_spell_transform_condition.value must be literal `true`",
                    ));
                }
                let mode = match exact_str(
                    &map["mode"],
                    "previous_turn_spell_transform_condition.mode",
                )? {
                    "no_spells" => PreviousTurnSpellMode::NoSpells,
                    "one_player_two_or_more" => PreviousTurnSpellMode::OnePlayerTwoOrMore,
                    other => {
                        return Err(LoweringError::native(format!(
                            "unsupported previous_turn_spell_transform_condition mode `{other}`"
                        )));
                    }
                };
                intervening = Some(StepBeginInterveningSpec::NativePublic(
                    PublicCondition::PreviousTurnSpellCondition { mode },
                ));
            }
            "upkeep_source_other_subtype_absence_v1" => {
                if intervening.is_some() {
                    return Err(LoweringError::native(
                        "step.begin carries multiple intervening condition clauses",
                    ));
                }
                if !map_has_exact_keys(map, &["field", "op", "value"]) {
                    return Err(LoweringError::native(
                        "upkeep_source_other_subtype_absence_v1 clause has unexpected keys",
                    ));
                }
                if exact_str(&map["op"], "upkeep_source_other_subtype_absence_v1.op")? != "eq" {
                    return Err(LoweringError::native(
                        "upkeep_source_other_subtype_absence_v1 must use op `eq`",
                    ));
                }
                let subtype =
                    exact_nonempty_str(&map["value"], "upkeep_source_other_subtype_absence_v1.value")?;
                if subtype.len() > 64
                    || !subtype
                        .bytes()
                        .all(|b| b.is_ascii_lowercase() || b == b'-')
                {
                    return Err(LoweringError::native(format!(
                        "unsupported upkeep_source_other_subtype_absence_v1 subtype `{subtype}`"
                    )));
                }
                intervening = Some(StepBeginInterveningSpec::NativeIntervening(
                    InterveningCondition::BattlefieldCountAtMost {
                        quantity: QueryQuantity {
                            domain: QueryDomain::Battlefield,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                subtypes_all: vec![subtype.to_string()],
                                exclude_source: true,
                                ..ObjectPredicate::default()
                            },
                            reduction: QueryReduction::Count,
                        },
                        maximum: 0,
                    },
                ));
            }
            _ => return Ok(None),
        }
    }

    let (step, extra_steps) = match (direct_step, saw_main, phase_step, multi_phases) {
        (Some(step), false, None, None) => (step, None),
        (None, true, Some(step), None) => (step, None),
        (None, true, None, Some(steps)) => (steps[0], Some(steps)),
        _ => return Ok(None),
    };
    if only_first_postcombat_main && (step != Step::PostcombatMain || extra_steps.is_some()) {
        return Err(LoweringError::native(
            "later_than_second_main_phase requires step `postcombat_main`",
        ));
    }

    let player = player.unwrap_or(StepBeginPlayerSpec::Controller(PlayerRelation::Any));
    if require_opponent_end_step
        && (step != Step::End
            || extra_steps.is_some()
            || !matches!(
                player,
                StepBeginPlayerSpec::Controller(PlayerRelation::Opponent)
            ))
    {
        return Err(LoweringError::native(
            "opposing_end_step_permanent_advantage_v1 requires opponent end_step",
        ));
    }
    let intervening =
        intervening.map(|spec| promote_step_dependent_conditions(step, player, spec));

    Ok(Some(StepBeginSpec {
        source,
        step,
        extra_steps,
        player,
        only_first_postcombat_main,
        limit,
        intervening,
    }))
}

fn promote_step_dependent_conditions(
    step: Step,
    player: StepBeginPlayerSpec,
    spec: StepBeginInterveningSpec,
) -> StepBeginInterveningSpec {
    match spec {
        StepBeginInterveningSpec::Proposed(ProposedPublicCondition::PublicFact {
            ref fact,
            amount: 1,
            fact_parameter: None,
        }) if fact == "controller_is_active_monarch"
            && matches!(
                player,
                StepBeginPlayerSpec::Controller(PlayerRelation::Controller)
            ) =>
        {
            StepBeginInterveningSpec::NativePublic(PublicCondition::ControllerIsMonarch)
        }
        StepBeginInterveningSpec::Proposed(ProposedPublicCondition::PublicFact {
            ref fact,
            amount: 1,
            ref fact_parameter,
        }) if fact == "opponent_has_greater_metric"
            && fact_parameter.as_deref() == Some("land_count")
            && step == Step::Upkeep =>
        {
            StepBeginInterveningSpec::NativeIntervening(
                InterveningCondition::OpponentHasMoreLands,
            )
        }
        other => other,
    }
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

    // Route `source_matches_query` carrying non-default extra predicate / `state_predicate`
    // keys through the strict W8 parser so they are never silently ignored by generic
    // `lower_public_condition`. Attachment flags (`enchanted` / `equipped`) are allowed
    // through to `lower_public_condition`, then verified by
    // `source_matches_query_preserves_attachment_flags` so they can never be silently dropped.
    if kind == "source_matches_query" {
        if let Some(pred) = map.get("predicate").and_then(Value::as_object) {
            if pred.get("zones") == Some(&serde_json::json!(["command"])) {
                return parse_source_matches_query_spec(map, cond_sv);
            }
            if let Some(state_pred) = pred.get("state_predicate").and_then(Value::as_object) {
                let has_extra_pred_keys = pred.iter().any(|(key, val)| {
                    !matches!(key.as_str(), "zones" | "state_predicate")
                        && is_non_default_json_value(val)
                });
                let has_extra_state_keys = state_pred.iter().any(|(key, val)| {
                    !matches!(key.as_str(), "tapped" | "enchanted" | "equipped")
                        && is_non_default_json_value(val)
                });
                if has_extra_pred_keys || has_extra_state_keys {
                    return parse_source_matches_query_spec(map, cond_sv);
                }
            }
        }
    }

    // Keep this fact in the step-dependent path until the step is known.
    if kind == "public_fact_at_least"
        && map.get("fact").and_then(Value::as_str) == Some("opponent_has_greater_metric")
        && map.get("fact_parameter").and_then(Value::as_str) == Some("land_count")
    {
        return parse_public_fact_spec(map, cond_sv);
    }

    // 2. Native-first attempt: anything already lowered cleanly by `quantities::lower_public_condition`
    //    becomes `NativePublic` (or `NativeIntervening` for closed battlefield count queries).
    if kind != "public_power_aggregate_at_least" {
        if let Ok(public_cond) = lower_public_condition(raw, schema_version) {
            if kind != "source_matches_query"
                || source_matches_query_preserves_attachment_flags(map, &public_cond)
            {
                if let Some(native_ic) = try_promote_to_native_intervening(&public_cond) {
                    return Ok(StepBeginInterveningSpec::NativeIntervening(native_ic));
                }
                return Ok(StepBeginInterveningSpec::NativePublic(public_cond));
            }
        }
    }

    // 3. Dedicated W8 parsers for every remaining corpus-verified envelope:
    match kind {
        "history_count_at_least" | "history_count_at_most" => {
            parse_history_count_spec(map, kind, cond_sv)
        }
        "public_fact_at_least" => parse_public_fact_spec(map, cond_sv),
        "source_matches_query" => parse_source_matches_query_spec(map, cond_sv),
        "upkeep_participant_hand_count" => parse_upkeep_participant_hand_count(map, cond_sv),
        "public_power_aggregate_at_least" => {
            let spec = parse_public_power_aggregate_at_least(schema_version, map)?;
            if spec.controller_relation == AggregateControllerRelation::SourceController {
                if spec.characteristic == NumericCharacteristicKind::Power
                    && spec.reduction == PowerAggregateReduction::DistinctCount
                {
                    return Ok(StepBeginInterveningSpec::NativePublic(
                        PublicCondition::ControllerControlsDistinctCreaturePowersAtLeast {
                            minimum: spec.amount as u32,
                        },
                    ));
                }
                if spec.reduction == PowerAggregateReduction::Sum && spec.amount >= 1 {
                    let characteristic = match spec.characteristic {
                        NumericCharacteristicKind::Power => EffectiveStat::Power,
                        NumericCharacteristicKind::Toughness => EffectiveStat::Toughness,
                    };
                    return Ok(StepBeginInterveningSpec::NativePublic(
                        PublicCondition::PublicPowerAggregateAtLeast {
                            characteristic,
                            reduction: NativePowerAggregateReduction::Sum,
                            minimum: spec.amount,
                        },
                    ));
                }
            }
            Err(LoweringError::native(format!(
                "unsupported public_power_aggregate_at_least characteristic={:?} reduction={:?}",
                spec.characteristic, spec.reduction
            )))
        }
        "controller_creatures_total_toughness_at_least" => {
            if !map_has_exact_keys(map, FPSC_TOTAL_TOUGHNESS_KEYS) || cond_sv != 1 {
                return Err(LoweringError::native(format!(
                    "malformed `controller_creatures_total_toughness_at_least` envelope (sv={cond_sv})"
                )));
            }
            let minimum = exact_i32(
                &map["minimum"],
                "controller_creatures_total_toughness_at_least.minimum",
            )?;
            if minimum < 1 {
                return Err(LoweringError::native(
                    "controller_creatures_total_toughness_at_least minimum must be positive",
                ));
            }
            Ok(StepBeginInterveningSpec::NativePublic(
                PublicCondition::PublicPowerAggregateAtLeast {
                    characteristic: EffectiveStat::Toughness,
                    reduction: NativePowerAggregateReduction::Sum,
                    minimum,
                },
            ))
        }
        "source_entered_before_this_turn" => {
            if !map_has_exact_keys(map, FPSC_SIMPLE_KEYS)
                || cond_sv != 1
                || !map["amount"].is_null()
                || !map["counter_name"].is_null()
            {
                return Err(LoweringError::native(format!(
                    "malformed `source_entered_before_this_turn` envelope (sv={cond_sv})"
                )));
            }
            Ok(StepBeginInterveningSpec::NativePublic(
                PublicCondition::SourceEnteredBeforeThisTurn,
            ))
        }
        "source_dealt_damage_to_opponent_this_turn" => {
            if !map_has_exact_keys(map, FPSC_SOURCE_DAMAGE_OPP_KEYS) || cond_sv != 1 {
                return Err(LoweringError::native(format!(
                    "malformed `source_dealt_damage_to_opponent_this_turn` envelope (sv={cond_sv})"
                )));
            }
            let require_combat = exact_bool(
                &map["require_combat"],
                "source_dealt_damage_to_opponent_this_turn.require_combat",
            )?;
            Ok(StepBeginInterveningSpec::NativePublic(
                PublicCondition::SourceDealtDamageToOpponentThisTurn { require_combat },
            ))
        }
        "controller_creature_keyword_absence" => {
            if !map_has_exact_keys(map, FPSC_CREATURE_KEYWORD_ABSENCE_KEYS) || cond_sv != 1 {
                return Err(LoweringError::native(format!(
                    "malformed `controller_creature_keyword_absence` envelope (sv={cond_sv})"
                )));
            }
            let kw_name = exact_nonempty_str(
                &map["keyword"],
                "controller_creature_keyword_absence.keyword",
            )?;
            let keyword = keyword_from_name(kw_name).ok_or_else(|| {
                LoweringError::native(format!(
                    "unsupported controller_creature_keyword_absence keyword `{kw_name}`"
                ))
            })?;
            Ok(StepBeginInterveningSpec::NativeIntervening(
                InterveningCondition::BattlefieldCountAtMost {
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            keywords_all: vec![keyword],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::Count,
                    },
                    maximum: 0,
                },
            ))
        }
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

fn is_non_default_json_value(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Array(a) => !a.is_empty(),
        Value::String(s) => !s.is_empty(),
        Value::Object(o) => !o.is_empty(),
        _ => true,
    }
}

fn source_matches_query_preserves_attachment_flags(
    map: &Map<String, Value>,
    public_cond: &PublicCondition,
) -> bool {
    let Some(state_pred) = map
        .get("predicate")
        .and_then(Value::as_object)
        .and_then(|pred| pred.get("state_predicate"))
        .and_then(Value::as_object)
    else {
        return true;
    };
    let opt_flag = |key: &str| -> Result<Option<bool>, ()> {
        match state_pred.get(key) {
            None | Some(Value::Null) => Ok(None),
            Some(Value::Bool(b)) => Ok(Some(*b)),
            Some(_) => Err(()),
        }
    };
    let (Ok(enchanted), Ok(equipped)) = (opt_flag("enchanted"), opt_flag("equipped")) else {
        return false;
    };
    if enchanted.is_none() && equipped.is_none() {
        return true;
    }
    match public_cond {
        PublicCondition::ObjectMatches { predicate, .. } => {
            let lowered_state = predicate.state_predicate.as_ref();
            let enc_ok = enchanted.map_or(true, |expected| {
                lowered_state.and_then(|s| s.enchanted) == Some(expected)
            });
            let eq_ok = equipped.map_or(true, |expected| {
                lowered_state.and_then(|s| s.equipped) == Some(expected)
            });
            enc_ok && eq_ok
        }
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity,
            minimum: 1,
        } if quantity.domain == QueryDomain::AttachedToSource
            && quantity.reduction == QueryReduction::Count =>
        {
            matches!(
                (enchanted, equipped),
                (Some(true), None) | (None, Some(true))
            )
        }
        _ => false,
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

fn into_native_public(spec: &StepBeginInterveningSpec) -> Option<PublicCondition> {
    match spec {
        StepBeginInterveningSpec::NativePublic(cond) => Some(cond.clone()),
        StepBeginInterveningSpec::NativeIntervening(
            InterveningCondition::BattlefieldCountAtLeast { quantity, minimum },
        ) => Some(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: quantity.clone(),
            minimum: *minimum,
        }),
        StepBeginInterveningSpec::NativeIntervening(
            InterveningCondition::BattlefieldCountAtMost { quantity, maximum },
        ) => Some(PublicCondition::QuantityAtMost {
            quantity: quantity.clone(),
            maximum: *maximum,
        }),
        _ => None,
    }
}

fn native_turn_history_condition(
    metric: TurnMetric,
    comparison: StepBeginComparison,
    threshold: i32,
) -> PublicCondition {
    let quantity = QueryQuantity {
        domain: QueryDomain::TurnHistory(metric),
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    match comparison {
        StepBeginComparison::AtLeast => PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity,
            minimum: threshold,
        },
        StepBeginComparison::AtMost => PublicCondition::QuantityAtMost {
            quantity,
            maximum: threshold,
        },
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
    let native_terms: Option<Vec<PublicCondition>> =
        parsed_terms.iter().map(into_native_public).collect();
    if let Some(conditions) = native_terms {
        let cond = if kind == "all" {
            PublicCondition::All { conditions }
        } else {
            PublicCondition::Any { conditions }
        };
        return Ok(StepBeginInterveningSpec::NativePublic(cond));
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
    let has_origin = hq.contains_key("origin");
    let has_excluded_origin = hq.contains_key("excluded_origin");
    let is_source_only_shape = map_has_exact_keys(hq, HISTORY_QUERY_KEYS_WITH_SOURCE_ONLY);
    let is_creature_subtype_died_shape =
        map_has_exact_keys(hq, HISTORY_QUERY_KEYS_WITH_CREATURE_SUBTYPE_DIED);
    let is_creature_subtype_entered_shape =
        map_has_exact_keys(hq, HISTORY_QUERY_KEYS_WITH_CREATURE_SUBTYPE_ENTERED);
    let is_artifact_subtype_shape =
        map_has_exact_keys(hq, HISTORY_QUERY_KEYS_WITH_ARTIFACT_SUBTYPE);
    let has_non_null_origin = has_origin && !hq["origin"].is_null();
    let keys_ok = map_has_exact_keys(hq, HISTORY_QUERY_KEYS)
        || (map_has_exact_keys(hq, HISTORY_QUERY_KEYS_WITH_ORIGIN)
            && (hq["origin"].is_null() || hq["origin"].is_string()))
        || (map_has_exact_keys(hq, HISTORY_QUERY_KEYS_WITH_EXCLUDED_ORIGIN)
            && (hq["excluded_origin"].is_null()
                || hq["excluded_origin"].as_str() == Some("battlefield")))
        || is_source_only_shape
        || is_creature_subtype_died_shape
        || is_creature_subtype_entered_shape
        || is_artifact_subtype_shape;
    if !keys_ok {
        return Err(LoweringError::native(
            "history_query does not match expected schema keys",
        ));
    }
    let exclude_battlefield_origin = if has_excluded_origin {
        match hq.get("excluded_origin") {
            Some(Value::Null) => false,
            Some(Value::String(s)) if s == "battlefield" => true,
            _ => {
                return Err(LoweringError::native(
                    "history_query.excluded_origin must be null or `battlefield`",
                ));
            }
        }
    } else {
        false
    };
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
    if has_origin && !types_any.is_empty() {
        return Err(LoweringError::native(
            "history_query with `origin: null` and non-empty `types_any` is unsupported",
        ));
    }
    if exclude_battlefield_origin && event != "card_arrived_graveyard" {
        return Err(LoweringError::native(
            "history_query.excluded_origin=`battlefield` is only supported on `card_arrived_graveyard`",
        ));
    }
    if has_non_null_origin {
        if event != "spell_cast"
            || reduction != "count"
            || !types_all.is_empty()
            || !types_any.is_empty()
            || !excluded_types.is_empty()
        {
            return Err(LoweringError::native(
                "history_query with non-null `origin` is only supported on unfiltered `spell_cast` count",
            ));
        }
        let origin_zone = parse_zone(exact_str(&hq["origin"], "history_query.origin")?)?;
        return Ok(StepBeginInterveningSpec::NativePublic(
            native_turn_history_condition(
                TurnMetric::SpellsCastFromOrigin {
                    scope,
                    origin: origin_zone,
                },
                comparison,
                threshold,
            ),
        ));
    }
    if is_source_only_shape {
        let source_only = exact_bool(&hq["source_only"], "history_query.source_only")?;
        if source_only
            && comparison == StepBeginComparison::AtLeast
            && threshold == 1
            && event == "permanent_counter_received"
            && reduction == "count"
            && scope == ZoneScope::AllPlayers
            && types_all.is_empty()
            && types_any.is_empty()
            && excluded_types.is_empty()
        {
            return Ok(StepBeginInterveningSpec::NativePublic(
                PublicCondition::SourceReceivedCounterThisTurn,
            ));
        }
        return Err(LoweringError::native(
            "unsupported history_query `source_only` envelope on step.begin",
        ));
    }
    if is_creature_subtype_died_shape {
        let exclude_source = exact_bool(&hq["exclude_source"], "history_query.exclude_source")?;
        let subtype = exact_nonempty_str(&hq["creature_subtype"], "history_query.creature_subtype")?;
        if exclude_source
            && hq["token"].is_null()
            && comparison == StepBeginComparison::AtLeast
            && threshold == 1
            && event == "permanent_died"
            && reduction == "count"
            && scope == ZoneScope::Controller
            && types_all.is_empty()
            && types_any.is_empty()
            && excluded_types.is_empty()
            && np_card_program::artifacts::quantity::is_valid_player_maximum_subtype(subtype)
        {
            return Ok(StepBeginInterveningSpec::NativePublic(
                PublicCondition::OtherPermanentSubtypeDiedThisTurn {
                    subtype: subtype.to_string(),
                },
            ));
        }
        return Err(LoweringError::native(
            "unsupported history_query `creature_subtype` death envelope on step.begin",
        ));
    }
    if is_creature_subtype_entered_shape {
        let exclude_source = exact_bool(&hq["exclude_source"], "history_query.exclude_source")?;
        let subtype = exact_nonempty_str(&hq["creature_subtype"], "history_query.creature_subtype")?;
        if exclude_source
            && comparison == StepBeginComparison::AtLeast
            && threshold == 1
            && event == "permanent_entered"
            && reduction == "count"
            && scope == ZoneScope::Controller
            && types_all.is_empty()
            && types_any.is_empty()
            && excluded_types.is_empty()
            && np_card_program::artifacts::quantity::is_valid_player_maximum_subtype(subtype)
        {
            return Ok(StepBeginInterveningSpec::NativePublic(
                PublicCondition::OtherPermanentSubtypeEnteredThisTurn {
                    subtype: subtype.to_string(),
                },
            ));
        }
        return Err(LoweringError::native(
            "unsupported history_query `creature_subtype` entry envelope on step.begin",
        ));
    }
    if is_artifact_subtype_shape {
        let subtype = exact_nonempty_str(&hq["artifact_subtype"], "history_query.artifact_subtype")?;
        if comparison == StepBeginComparison::AtLeast
            && threshold == 1
            && event == "artifact_subtype_sacrificed"
            && reduction == "count"
            && scope == ZoneScope::Controller
            && types_all.is_empty()
            && types_any.is_empty()
            && excluded_types.is_empty()
            && np_card_program::artifacts::quantity::is_valid_player_maximum_subtype(subtype)
        {
            return Ok(StepBeginInterveningSpec::NativePublic(
                PublicCondition::ArtifactSubtypeSacrificedThisTurn {
                    subtype: subtype.to_string(),
                },
            ));
        }
        return Err(LoweringError::native(
            "unsupported history_query `artifact_subtype` sacrifice envelope on step.begin",
        ));
    }

    let native_metric = match (
        event,
        reduction,
        types_all.as_slice(),
        types_any.as_slice(),
        excluded_types.as_slice(),
    ) {
        ("player_gained_life", "sum_amount", [], [], []) => Some(TurnMetric::LifeGained { scope }),
        ("player_lost_life", "sum_amount", [], [], []) => Some(TurnMetric::LifeLost { scope }),
        ("spell_cast", "count", [], [], []) => Some(TurnMetric::SpellsCast { scope }),
        ("spell_cast", "count", [CardType::Creature], [], []) => {
            Some(TurnMetric::CreatureSpellsCast { scope })
        }
        ("spell_cast", "count", [], [], [CardType::Creature]) => {
            Some(TurnMetric::NoncreatureSpellsCast { scope })
        }
        ("spell_cast", "count", [], [CardType::Instant, CardType::Sorcery], [])
        | ("spell_cast", "count", [], [CardType::Sorcery, CardType::Instant], []) => {
            Some(TurnMetric::InstantOrSorcerySpellsCast { scope })
        }
        ("card_drawn", "count", [], [], []) => Some(TurnMetric::CardsDrawn { scope }),
        ("creature_died", "count", [], [], []) => Some(TurnMetric::CreaturesDied { scope }),
        ("permanent_left", "count", [], [], []) => Some(TurnMetric::PermanentsLeft {
            scope,
            exclude_lands: false,
        }),
        ("permanent_left", "count", [], [], [CardType::Land]) => Some(TurnMetric::PermanentsLeft {
            scope,
            exclude_lands: true,
        }),
        ("permanent_entered", "count", [], [], []) => Some(TurnMetric::PermanentsEntered {
            scope,
            card_type: None,
            exclude_lands: false,
        }),
        ("permanent_entered", "count", [card_type], [], []) => {
            Some(TurnMetric::PermanentsEntered {
                scope,
                card_type: Some(*card_type),
                exclude_lands: false,
            })
        }
        ("permanent_entered", "count", [], [], [CardType::Land]) => {
            Some(TurnMetric::PermanentsEntered {
                scope,
                card_type: None,
                exclude_lands: true,
            })
        }
        ("permanent_arrived_graveyard", "count", ta, tn, []) => {
            Some(TurnMetric::CardsArrivedGraveyard {
                scope,
                from_battlefield_only: true,
                exclude_battlefield_origin: false,
                types_all: ta.to_vec(),
                types_any: tn.to_vec(),
            })
        }
        ("card_arrived_graveyard", "count", ta, tn, []) => {
            Some(TurnMetric::CardsArrivedGraveyard {
                scope,
                from_battlefield_only: false,
                exclude_battlefield_origin,
                types_all: ta.to_vec(),
                types_any: tn.to_vec(),
            })
        }
        ("spell_warped", "count", [], [], []) => Some(TurnMetric::SpellsWarped { scope }),
        ("card_left_graveyard", "count", [], [], []) => {
            Some(TurnMetric::CardsLeftGraveyard { scope })
        }
        ("creature_attacked", "count", [], [], []) => {
            Some(TurnMetric::CreaturesAttacked { scope })
        }
        ("permanent_sacrificed", "count", [], [], []) => Some(TurnMetric::PermanentsSacrificed {
            scope,
            card_type: None,
        }),
        ("permanent_sacrificed", "count", [card_type], [], []) => {
            Some(TurnMetric::PermanentsSacrificed {
                scope,
                card_type: Some(*card_type),
            })
        }
        ("card_arrived_exile", "count", [], [], []) => Some(TurnMetric::CardsArrivedExile { scope }),
        ("permanent_arrived_hand", "count", [], [], []) => {
            Some(TurnMetric::PermanentsArrivedHand { scope })
        }
        _ => None,
    };
    if let Some(metric) = native_metric {
        return Ok(StepBeginInterveningSpec::NativePublic(
            native_turn_history_condition(metric, comparison, threshold),
        ));
    }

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
    if fact_parameter.is_none() {
        let native = match fact {
            "controller_life_gained_this_turn" => Some(native_turn_history_condition(
                TurnMetric::LifeGained {
                    scope: ZoneScope::Controller,
                },
                StepBeginComparison::AtLeast,
                amount,
            )),
            "controller_life_lost_this_turn" => Some(native_turn_history_condition(
                TurnMetric::LifeLost {
                    scope: ZoneScope::Controller,
                },
                StepBeginComparison::AtLeast,
                amount,
            )),
            "opponent_lost_life_this_turn" => Some(native_turn_history_condition(
                TurnMetric::LifeLost {
                    scope: ZoneScope::Opponent,
                },
                StepBeginComparison::AtLeast,
                amount,
            )),
            "any_creature_died_this_turn" => Some(native_turn_history_condition(
                TurnMetric::CreaturesDied {
                    scope: ZoneScope::AllPlayers,
                },
                StepBeginComparison::AtLeast,
                amount,
            )),
            "controller_permanent_left_this_turn" => Some(native_turn_history_condition(
                TurnMetric::PermanentsLeft {
                    scope: ZoneScope::Controller,
                    exclude_lands: false,
                },
                StepBeginComparison::AtLeast,
                amount,
            )),
            "controller_nonland_permanents_entered_this_turn" => {
                Some(native_turn_history_condition(
                    TurnMetric::PermanentsEntered {
                        scope: ZoneScope::Controller,
                        card_type: None,
                        exclude_lands: true,
                    },
                    StepBeginComparison::AtLeast,
                    amount,
                ))
            }
            "controller_artifacts_entered_this_turn" => Some(native_turn_history_condition(
                TurnMetric::PermanentsEntered {
                    scope: ZoneScope::Controller,
                    card_type: Some(CardType::Artifact),
                    exclude_lands: false,
                },
                StepBeginComparison::AtLeast,
                amount,
            )),
            "controller_controls_own_commander" if amount == 1 => {
                Some(PublicCondition::ControllerControlsOwnCommander)
            }
            "controller_tokens_created_this_turn" if amount == 1 => {
                Some(PublicCondition::ControllerCreatedTokenThisTurn)
            }
            "controller_attacked_this_turn" if amount == 1 => {
                Some(PublicCondition::ControllerAttackedThisTurn)
            }
            "controller_graveyard_distinct_card_types" => Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Graveyard {
                        scope: ZoneScope::Controller,
                    },
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::DistinctTypes,
                },
                minimum: amount,
            }),
            "controller_graveyard_distinct_mana_values" => {
                Some(PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::Graveyard {
                            scope: ZoneScope::Controller,
                        },
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::DistinctManaValues,
                    },
                    minimum: amount,
                })
            }
            "controller_life_above_starting" => {
                Some(PublicCondition::ControllerLifeAboveStartingAtLeast { minimum: amount })
            }
            "opponent_creature_count_maximum" => {
                Some(PublicCondition::AnyOpponentCreatureCountAtLeast { minimum: amount })
            }
            "controller_other_creatures_entered_this_turn" => {
                Some(PublicCondition::OtherCreatureEnteredThisTurnAtLeast { minimum: amount })
            }
            "controls_a_greatest_mana_value_artifact" if amount == 1 => {
                Some(PublicCondition::ControlsGreatestManaValueArtifact)
            }
            "controls_each_greatest_power_creature" if amount == 1 => {
                Some(PublicCondition::ControlsEachGreatestPowerCreature)
            }
            "controller_has_the_initiative" if amount == 1 => {
                Some(PublicCondition::ControllerHasTheInitiative)
            }
            _ => None,
        };
        if let Some(cond) = native {
            return Ok(StepBeginInterveningSpec::NativePublic(cond));
        }
    }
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
    if zone == Zone::Command && map["predicate"] == serde_json::json!({
        "colors_all":[], "colors_any":[], "controller":null, "exclude_ref":null,
        "excluded_types":[], "include_phased_out":false, "keywords_all":[],
        "known_to_actor":null, "owner":null, "subtypes_all":[], "supertypes_all":[],
        "tapped":null, "token":null, "types_all":[], "types_any":[], "zones":["command"]
    }) {
        return Ok(StepBeginInterveningSpec::NativeIntervening(
            InterveningCondition::SourceInZone { zone },
        ));
    }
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
    if let Some(tapped_val) = tapped {
        if enchanted.is_none()
            && equipped.is_none()
            && pred.iter().all(|(key, val)| {
                matches!(key.as_str(), "zones" | "state_predicate")
                    || !is_non_default_json_value(val)
            })
            && state_pred.iter().all(|(key, val)| {
                matches!(key.as_str(), "tapped" | "enchanted" | "equipped")
                    || !is_non_default_json_value(val)
            })
        {
            return Ok(StepBeginInterveningSpec::NativePublic(
                PublicCondition::ObjectMatches {
                    subject: ConditionSubject::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        tapped: Some(tapped_val),
                        ..ObjectPredicate::default()
                    },
                },
            ));
        }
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
        "at_least" => HandCountComparison::AtLeast,
        "at_most" => HandCountComparison::AtMost,
        "equal" => HandCountComparison::Equal,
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
    Ok(StepBeginInterveningSpec::NativePublic(
        PublicCondition::UpkeepParticipantHandCount {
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
        subject: np_card_program::artifacts::quantity::ConditionSubject::Source,
        quantity,
        minimum,
    };
    Ok(StepBeginInterveningSpec::NativePublic(cond))
}

// ---------------------------------------------------------------------------
// Gap collection
// ---------------------------------------------------------------------------

fn collect_spec_gaps(spec: &StepBeginSpec, gaps: &mut Vec<StepBeginGap>) {
    if spec.source == StepBeginSourceRoster::Command && spec.limit.is_some() {
        gaps.push(StepBeginGap::MissingCommandStepLimitSupport);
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
        StepBeginPlayerSpec::Controller(_)
        | StepBeginPlayerSpec::Owner
        | StepBeginPlayerSpec::AttachedPermanentController { .. }
        | StepBeginPlayerSpec::AttachedPlayer
        | StepBeginPlayerSpec::ChosenOpponent => {}
    }
    if let Some(intervening) = &spec.intervening {
        collect_intervening_gaps(intervening, gaps);
    }
}

fn collect_intervening_gaps(spec: &StepBeginInterveningSpec, gaps: &mut Vec<StepBeginGap>) {
    match spec {
        StepBeginInterveningSpec::NativeIntervening(_)
        | StepBeginInterveningSpec::NativePublic(_) => {}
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

// ---------------------------------------------------------------------------
// Unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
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
            let mut ab = make_ability(
                "battlefield",
                json!({"field": "step", "op": "eq", "value": "upkeep"}),
            );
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
    fn lowers_native_public_facts_and_classifies_remaining() {
        let lowered_facts: &[(&str, i32)] = &[
            ("controller_life_gained_this_turn", 3),
            ("any_creature_died_this_turn", 1),
            ("controller_permanent_left_this_turn", 1),
            ("controller_controls_own_commander", 1),
            ("opponent_lost_life_this_turn", 1),
            ("controller_nonland_permanents_entered_this_turn", 2),
            ("controller_artifacts_entered_this_turn", 1),
            ("controller_tokens_created_this_turn", 1),
            ("controller_attacked_this_turn", 1),
        ];
        let pending_facts: &[(&str, i32, Option<&str>)] = &[
            ("opponent_has_greater_metric", 2, Some("land_count")),
            ("opponent_has_greater_metric", 1, Some("creature_count")),
        ];
        with_ctx(6, |ctx| {
            for &(fact, amount) in lowered_facts {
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
                            "fact_parameter": null,
                        }),
                    ),
                );
                let result = classify_step_begin_w8(ctx, &ab);
                assert!(
                    matches!(result, StepBeginClassification::Lowered(_)),
                    "expected Lowered for fact={fact}, got {result:?}"
                );
            }
            for &(fact, amount, param) in pending_facts {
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
                if param == Some("creature_count") {
                    assert!(
                        matches!(result, StepBeginClassification::Lowered(_)),
                        "expected Lowered for fact={fact} ({param:?}), got {result:?}"
                    );
                } else {
                    assert!(
                        matches!(
                            result,
                            StepBeginClassification::PendingNativeExtension { .. }
                        ),
                        "expected PendingNativeExtension for fact={fact} ({param:?}), got {result:?}"
                    );
                }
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
                    StepBeginClassification::Lowered(AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    }) => {
                        assert_eq!(
                            sub.timing,
                            Timing::Step {
                                step: Step::Upkeep,
                                player: StepPlayer::AttachedPermanentController {
                                    required_type: expected
                                },
                                only_first_postcombat_main: false,
                            }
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
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::QuantityAtLeast {
                                subject: ConditionSubject::Source,
                                quantity: QueryQuantity {
                                    domain: QueryDomain::TurnHistory(TurnMetric::CardsDiscarded {
                                        scope: ZoneScope::Opponent,
                                    }),
                                    predicate: ObjectPredicate::default(),
                                    reduction: QueryReduction::Count,
                                },
                                minimum: 1,
                            },
                        })
                    );
                }
                other => panic!("unexpected classification: {other:?}"),
            }

            let pending = make_ability(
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
                            "event": "permanent_died",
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
            match classify_step_begin_w8(ctx, &pending) {
                StepBeginClassification::PendingNativeExtension { gaps, .. } => {
                    assert!(matches!(
                        gaps.as_slice(),
                        [StepBeginGap::MissingTurnMetric {
                            metric: ProposedTurnMetric::PermanentDied {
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
    fn lowers_exact_command_card_upkeep_zone_guard() {
        with_ctx(6, |ctx| {
            let mut ability = make_ability("command", fpsc_wrap(
                "upkeep",
                json!({"field":"player","op":"eq","value":"$source.controller"}),
                json!({
                    "schema_version":2,"kind":"source_matches_query","amount":null,
                    "counter_name":null,"quantity":null,"predicate":{
                        "colors_all":[], "colors_any":[], "controller":null, "exclude_ref":null,
                        "excluded_types":[], "include_phased_out":false, "keywords_all":[],
                        "known_to_actor":null, "owner":null, "subtypes_all":[], "supertypes_all":[],
                        "tapped":null, "token":null, "types_all":[], "types_any":[], "zones":["command"]
                    }
                }),
            ));
            ability.effects.push(json!({"op":"life","player":"$controller","delta":2}));
            ability.coverage.extend([
                "current_ability_fragment_required".into(),
                "intervening_condition".into(),
                "fixed_public_state_intervening_condition".into(),
            ]);
            ability.capability_dependencies.push("trigger.condition.command_source_upkeep_life".into());
            let lower = |ability: &np_lowering_input::input::AbilityIR| crate::lower_trigger(ctx, ability, &crate::noop_hooks());
            assert!(matches!(lower(&ability).unwrap(), Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Command,
                    timing: Timing::Step {
                        step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller), ..
                    },
                    intervening: Some(InterveningCondition::SourceInZone { zone: Zone::Command }),
                    ..
                }),
            })));
            let mut emblem = ability.clone();
            emblem.capability_dependencies.push("object.emblem.compiled_abilities".into());
            assert!(lower(&emblem).unwrap().is_none());
            // Add a source qualifier. It must not disappear into a zone-only check.
            ability.event_condition.as_mut().unwrap()["all"][1]["condition"]["predicate"]["types_all"]
                = json!(["creature"]);
            assert!(matches!(lower(&ability), Ok(None) | Err(_)));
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
                    assert!(gaps.contains(&StepBeginGap::MissingSourceMatchesQueryZone {
                        zone: Zone::Command
                    }));
                }
                other => panic!("unexpected classification: {other:?}"),
            }

            let cmd_plain = make_ability(
                "command",
                json!({
                    "all": [
                        { "field": "step", "op": "eq", "value": "upkeep" },
                        { "field": "player", "op": "ne", "value": "$source.controller" }
                    ]
                }),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &cmd_plain),
                StepBeginClassification::Lowered(_)
            ));

            let tapped = make_ability(
                "battlefield",
                json!({
                    "all": [
                        {
                            "all": [
                                { "field": "player", "op": "eq", "value": "$source.controller" },
                                { "field": "step", "op": "eq", "value": "end_step" }
                            ]
                        },
                        {
                            "field": "fixed_public_state_condition",
                            "op": "truthy",
                            "value": true,
                            "condition": {
                                "kind": "source_matches_query",
                                "amount": null,
                                "counter_name": null,
                                "quantity": null,
                                "schema_version": 2,
                                "predicate": {
                                    "zones": ["battlefield"],
                                    "state_predicate": { "tapped": true }
                                }
                            }
                        }
                    ]
                }),
            );
            match classify_step_begin_w8(ctx, &tapped) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::ObjectMatches {
                                subject: ConditionSubject::Source,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    tapped: Some(true),
                                    ..ObjectPredicate::default()
                                },
                            },
                        })
                    );
                }
                other => panic!("expected Lowered ObjectMatches(tapped=true), got {other:?}"),
            }

            let untapped = make_ability(
                "battlefield",
                fpsc_wrap(
                    "upkeep",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "source_matches_query",
                        "amount": null,
                        "counter_name": null,
                        "quantity": null,
                        "schema_version": 2,
                        "predicate": {
                            "zones": ["battlefield"],
                            "state_predicate": { "tapped": false }
                        }
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &untapped) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::ObjectMatches {
                                subject: ConditionSubject::Source,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    tapped: Some(false),
                                    ..ObjectPredicate::default()
                                },
                            },
                        })
                    );
                }
                other => panic!("expected Lowered ObjectMatches(tapped=false), got {other:?}"),
            }

            // Negative tests: extra predicate/state_predicate keys (beyond tapped/enchanted/equipped) stay Pending.
            for pred in [
                json!({
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "state_predicate": { "tapped": true }
                }),
                json!({
                    "zones": ["battlefield"],
                    "state_predicate": { "tapped": true, "attacking": true }
                }),
            ] {
                let ab = make_ability(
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
                            "predicate": pred
                        }),
                    ),
                );
                assert!(
                    matches!(
                        classify_step_begin_w8(ctx, &ab),
                        StepBeginClassification::PendingNativeExtension { .. }
                    ),
                    "expected PendingNativeExtension for predicate={pred}"
                );
            }
        });
    }

    #[test]
    fn lowers_controller_is_active_monarch_only_for_controller_step() {
        let monarch_fact = json!({
            "kind": "public_fact_at_least",
            "amount": 1,
            "counter_name": null,
            "predicate": null,
            "quantity": null,
            "schema_version": 4,
            "fact": "controller_is_active_monarch",
            "fact_parameter": null,
        });
        with_ctx(6, |ctx| {
            for player_clause in [
                json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                json!({"field": "active_player", "op": "eq", "value": "$source.controller"}),
            ] {
                let ab = make_ability(
                    "battlefield",
                    fpsc_wrap("end_step", player_clause, monarch_fact.clone()),
                );
                match classify_step_begin_w8(ctx, &ab) {
                    StepBeginClassification::Lowered(AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    }) => {
                        assert_eq!(
                            sub.intervening,
                            Some(InterveningCondition::Public {
                                condition: PublicCondition::ControllerIsMonarch,
                            })
                        );
                    }
                    other => panic!("expected Lowered ControllerIsMonarch, got {other:?}"),
                }
            }

            // Order-independent: fixed_public_state_condition before player clause still lowers.
            let reversed = make_ability(
                "battlefield",
                json!({
                    "all": [
                        {
                            "field": "fixed_public_state_condition",
                            "op": "truthy",
                            "value": true,
                            "condition": monarch_fact.clone()
                        },
                        { "field": "step", "op": "eq", "value": "end_step" },
                        { "field": "player", "op": "eq", "value": "$source.controller" }
                    ]
                }),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &reversed),
                StepBeginClassification::Lowered(_)
            ));

            // Negative tests: opponent, owner, or omitted player must NOT drop active-player check.
            for player_clause in [
                json!({"field": "player", "op": "ne", "value": "$source.controller"}),
                json!({"field": "player", "op": "eq", "value": "$source.owner"}),
            ] {
                let ab = make_ability(
                    "battlefield",
                    fpsc_wrap("end_step", player_clause, monarch_fact.clone()),
                );
                assert!(matches!(
                    classify_step_begin_w8(ctx, &ab),
                    StepBeginClassification::PendingNativeExtension { .. }
                ));
            }
            let any_player = make_ability(
                "battlefield",
                json!({
                    "all": [
                        { "field": "step", "op": "eq", "value": "end_step" },
                        {
                            "field": "fixed_public_state_condition",
                            "op": "truthy",
                            "value": true,
                            "condition": monarch_fact
                        }
                    ]
                }),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &any_player),
                StepBeginClassification::PendingNativeExtension { .. }
            ));
        });
    }

    #[test]
    fn card_arrived_graveyard_origin_null_only_without_types_any() {
        with_ctx(6, |ctx| {
            let empty_types_any = make_ability(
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
                            "event": "card_arrived_graveyard",
                            "excluded_types": [],
                            "origin": null,
                            "reduction": "count",
                            "relation": "controller",
                            "schema_version": 1,
                            "types_all": [],
                            "types_any": []
                        }
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &empty_types_any) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::QuantityAtLeast {
                                subject: ConditionSubject::Source,
                                quantity: QueryQuantity {
                                    domain: QueryDomain::TurnHistory(
                                        TurnMetric::CardsArrivedGraveyard {
                                            scope: ZoneScope::Controller,
                                            from_battlefield_only: false,
                                            exclude_battlefield_origin: false,
                                            types_all: Vec::new(),
                                            types_any: Vec::new(),
                                        }
                                    ),
                                    predicate: ObjectPredicate::default(),
                                    reduction: QueryReduction::Count,
                                },
                                minimum: 1,
                            },
                        })
                    );
                }
                other => panic!("expected Lowered CardsArrivedGraveyard, got {other:?}"),
            }

            let with_types_any = make_ability(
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
                            "event": "card_arrived_graveyard",
                            "excluded_types": [],
                            "origin": null,
                            "reduction": "count",
                            "relation": "controller",
                            "schema_version": 1,
                            "types_all": [],
                            "types_any": ["creature"]
                        }
                    }),
                ),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &with_types_any),
                StepBeginClassification::Rejected(_)
            ));

            let non_null_origin = make_ability(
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
                            "event": "card_arrived_graveyard",
                            "excluded_types": [],
                            "origin": "battlefield",
                            "reduction": "count",
                            "relation": "controller",
                            "schema_version": 1,
                            "types_all": [],
                            "types_any": []
                        }
                    }),
                ),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &non_null_origin),
                StepBeginClassification::Rejected(_)
            ));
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
                StepBeginClassification::Lowered(AbilityKind::Triggered { .. })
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
                StepBeginClassification::Lowered(_)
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
                StepBeginClassification::Lowered(_)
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
            assert!(matches!(
                classify_step_begin_w8(ctx, &combo),
                StepBeginClassification::Lowered(_)
            ));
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

    #[test]
    fn lowers_upkeep_participant_hand_count() {
        with_ctx(6, |ctx| {
            for (raw_cmp, expected_cmp, threshold) in [
                ("at_least", HandCountComparison::AtLeast, 4),
                ("at_most", HandCountComparison::AtMost, 1),
                ("equal", HandCountComparison::Equal, 0),
            ] {
                let ab = make_ability(
                    "battlefield",
                    fpsc_wrap(
                        "upkeep",
                        json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                        json!({
                            "kind": "upkeep_participant_hand_count",
                            "comparison": raw_cmp,
                            "schema_version": 1,
                            "threshold": threshold
                        }),
                    ),
                );
                match classify_step_begin_w8(ctx, &ab) {
                    StepBeginClassification::Lowered(AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    }) => {
                        assert_eq!(
                            sub.intervening,
                            Some(InterveningCondition::Public {
                                condition: PublicCondition::UpkeepParticipantHandCount {
                                    comparison: expected_cmp,
                                    threshold,
                                },
                            })
                        );
                    }
                    other => panic!("expected Lowered UpkeepParticipantHandCount, got {other:?}"),
                }
            }
        });
    }

    #[test]
    fn lowers_public_power_aggregate_distinct_count_coven() {
        with_ctx(6, |ctx| {
            let ab = make_ability(
                "battlefield",
                fpsc_wrap(
                    "end_step",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "public_power_aggregate_at_least",
                        "amount": 3,
                        "counter_name": null,
                        "schema_version": 9,
                        "aggregate": {
                            "characteristic": "power",
                            "controller_relation": "source_controller",
                            "reduction": "distinct_count",
                            "schema_version": 2,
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
                                "types_all": ["creature"],
                                "types_any": [],
                                "zones": ["battlefield"]
                            }
                        }
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &ab) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition:
                                PublicCondition::ControllerControlsDistinctCreaturePowersAtLeast {
                                    minimum: 3,
                                },
                        })
                    );
                }
                other => {
                    panic!(
                        "expected Lowered ControllerControlsDistinctCreaturePowersAtLeast, got {other:?}"
                    )
                }
            }
        });
    }

    #[test]
    fn source_matches_query_attachment_flag_soundness_guard() {
        use np_card_program::artifacts::object_predicate::ObjectStatePredicate;

        let make_map = |state_pred: Value| -> Map<String, Value> {
            json!({
                "kind": "source_matches_query",
                "amount": null,
                "counter_name": null,
                "quantity": null,
                "schema_version": 2,
                "predicate": {
                    "zones": ["battlefield"],
                    "state_predicate": state_pred
                }
            })
            .as_object()
            .unwrap()
            .clone()
        };

        // Silently dropped `enchanted: true` MUST be rejected.
        let dropped = PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                tapped: Some(true),
                ..ObjectPredicate::default()
            },
        };
        assert!(!source_matches_query_preserves_attachment_flags(
            &make_map(json!({ "tapped": true, "enchanted": true })),
            &dropped,
        ));

        // Preserved `state_predicate.enchanted == Some(true)` MUST be accepted.
        let preserved = PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                tapped: Some(true),
                state_predicate: Some(ObjectStatePredicate {
                    enchanted: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(source_matches_query_preserves_attachment_flags(
            &make_map(json!({ "tapped": true, "enchanted": true })),
            &preserved,
        ));

        // `QuantityAtLeast` over `AttachedToSource` accepts single positive flag only.
        let attached_count = PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::AttachedToSource,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    subtypes_any: vec!["equipment".to_string()],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        };
        assert!(source_matches_query_preserves_attachment_flags(
            &make_map(json!({ "equipped": true })),
            &attached_count,
        ));
        assert!(source_matches_query_preserves_attachment_flags(
            &make_map(json!({ "enchanted": true })),
            &attached_count,
        ));
        assert!(!source_matches_query_preserves_attachment_flags(
            &make_map(json!({ "equipped": false })),
            &attached_count,
        ));
        assert!(!source_matches_query_preserves_attachment_flags(
            &make_map(json!({ "enchanted": true, "equipped": true })),
            &attached_count,
        ));
    }

    #[test]
    fn lowers_op_and_wrapper_land_tax_sum_aggregates_toughness_and_subtype_absence() {
        with_ctx(6, |ctx| {
            // {"op": "and", "conditions": [...]} (Kaima, the Fractured Calm)
            let kaima = make_ability(
                "battlefield",
                json!({
                    "op": "and",
                    "conditions": [
                        { "field": "step", "op": "eq", "value": "end" },
                        { "field": "active_player", "op": "eq", "value": "$controller" }
                    ]
                }),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &kaima),
                StepBeginClassification::Lowered(_)
            ));

            // opponent_has_greater_metric + land_count (Land Tax)
            let land_tax = make_ability(
                "battlefield",
                fpsc_wrap(
                    "upkeep",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "public_fact_at_least",
                        "amount": 1,
                        "counter_name": null,
                        "predicate": null,
                        "quantity": null,
                        "schema_version": 4,
                        "fact": "opponent_has_greater_metric",
                        "fact_parameter": "land_count",
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &land_tax) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(sub.intervening, Some(InterveningCondition::OpponentHasMoreLands));
                }
                other => panic!("expected Lowered OpponentHasMoreLands, got {other:?}"),
            }

            // public_power_aggregate_at_least reduction=sum (Owlbear Shepherd / Surrak)
            let formidable = make_ability(
                "battlefield",
                fpsc_wrap(
                    "beginning_combat",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "public_power_aggregate_at_least",
                        "amount": 8,
                        "counter_name": null,
                        "schema_version": 9,
                        "aggregate": {
                            "characteristic": "power",
                            "controller_relation": "source_controller",
                            "reduction": "sum",
                            "schema_version": 1,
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
                                "types_all": ["creature"],
                                "types_any": [],
                                "zones": ["battlefield"]
                            }
                        }
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &formidable) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::PublicPowerAggregateAtLeast {
                                characteristic: EffectiveStat::Power,
                                reduction: NativePowerAggregateReduction::Sum,
                                minimum: 8,
                            },
                        })
                    );
                }
                other => panic!("expected Lowered Sum(Power), got {other:?}"),
            }

            // controller_creatures_total_toughness_at_least (Betor, Kin to All)
            let betor = make_ability(
                "battlefield",
                fpsc_wrap(
                    "end_step",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "controller_creatures_total_toughness_at_least",
                        "minimum": 10,
                        "schema_version": 1
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &betor) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::PublicPowerAggregateAtLeast {
                                characteristic: EffectiveStat::Toughness,
                                reduction: NativePowerAggregateReduction::Sum,
                                minimum: 10,
                            },
                        })
                    );
                }
                other => panic!("expected Lowered Sum(Toughness), got {other:?}"),
            }

            // upkeep_source_other_subtype_absence_v1 (Thopter Assembly)
            let thopter = make_ability(
                "battlefield",
                json!({
                    "all": [
                        { "field": "player", "op": "eq", "value": "$source.controller" },
                        { "field": "step", "op": "eq", "value": "upkeep" },
                        { "field": "upkeep_source_other_subtype_absence_v1", "op": "eq", "value": "thopter" }
                    ]
                }),
            );
            match classify_step_begin_w8(ctx, &thopter) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::BattlefieldCountAtMost {
                            quantity: QueryQuantity {
                                domain: QueryDomain::Battlefield,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    controller: ControllerRelation::ContextController,
                                    subtypes_all: vec!["thopter".to_string()],
                                    exclude_source: true,
                                    ..ObjectPredicate::default()
                                },
                                reduction: QueryReduction::Count,
                            },
                            maximum: 0,
                        })
                    );
                }
                other => panic!("expected Lowered BattlefieldCountAtMost, got {other:?}"),
            }

            // Top-level controller_is_active_monarch (Ginger, Queen of Sweets: each upkeep)
            let ginger = make_ability(
                "battlefield",
                json!({
                    "all": [
                        { "field": "step", "op": "eq", "value": "upkeep" },
                        { "field": "controller_is_active_monarch", "op": "eq", "value": true }
                    ]
                }),
            );
            match classify_step_begin_w8(ctx, &ginger) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.timing,
                        Timing::Step {
                            step: Step::Upkeep,
                            player: StepPlayer::Controller(PlayerRelation::Any),
                            only_first_postcombat_main: false,
                        }
                    );
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::ControllerIsMonarch,
                        })
                    );
                }
                other => panic!("expected Lowered ControllerIsMonarch for Ginger, got {other:?}"),
            }
            for bad in [
                json!({
                    "all": [
                        { "field": "step", "op": "eq", "value": "upkeep" },
                        { "field": "controller_is_active_monarch", "op": "eq", "value": false }
                    ]
                }),
                json!({
                    "all": [
                        { "field": "step", "op": "eq", "value": "upkeep" },
                        { "field": "controller_is_active_monarch", "op": "ne", "value": true }
                    ]
                }),
            ] {
                let ab = make_ability("battlefield", bad);
                assert!(matches!(
                    classify_step_begin_w8(ctx, &ab),
                    StepBeginClassification::Rejected(_)
                ));
            }
        });
    }

    #[test]
    fn lowers_implemented_history_metrics_and_keeps_unsupported_pending() {
        let make_hq = |event: &str, relation: &str, types_all: Vec<&str>| {
            fpsc_wrap(
                "end_step",
                json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                json!({
                    "kind": "history_count_at_least",
                    "amount": 1,
                    "counter_name": null,
                    "schema_version": 8,
                    "history_query": {
                        "event": event,
                        "excluded_types": [],
                        "reduction": "count",
                        "relation": relation,
                        "schema_version": 1,
                        "types_all": types_all,
                        "types_any": []
                    }
                }),
            )
        };
        with_ctx(6, |ctx| {
            let cases = [
                (
                    "card_left_graveyard",
                    "controller",
                    vec![],
                    TurnMetric::CardsLeftGraveyard {
                        scope: ZoneScope::Controller,
                    },
                ),
                (
                    "creature_attacked",
                    "controller",
                    vec![],
                    TurnMetric::CreaturesAttacked {
                        scope: ZoneScope::Controller,
                    },
                ),
                (
                    "permanent_sacrificed",
                    "controller",
                    vec![],
                    TurnMetric::PermanentsSacrificed {
                        scope: ZoneScope::Controller,
                        card_type: None,
                    },
                ),
                (
                    "permanent_sacrificed",
                    "opponents",
                    vec!["artifact"],
                    TurnMetric::PermanentsSacrificed {
                        scope: ZoneScope::Opponent,
                        card_type: Some(CardType::Artifact),
                    },
                ),
                (
                    "spell_warped",
                    "any_player",
                    vec![],
                    TurnMetric::SpellsWarped {
                        scope: ZoneScope::AllPlayers,
                    },
                ),
                (
                    "card_discarded",
                    "any_player",
                    vec![],
                    TurnMetric::CardsDiscarded {
                        scope: ZoneScope::AllPlayers,
                    },
                ),
            ];
            for (event, relation, types_all, expected_metric) in cases {
                let ab = make_ability("battlefield", make_hq(event, relation, types_all));
                match classify_step_begin_w8(ctx, &ab) {
                    StepBeginClassification::Lowered(AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    }) => {
                        assert_eq!(
                            sub.intervening,
                            Some(InterveningCondition::Public {
                                condition: PublicCondition::QuantityAtLeast {
                                    subject: ConditionSubject::Source,
                                    quantity: QueryQuantity {
                                        domain: QueryDomain::TurnHistory(expected_metric),
                                        predicate: ObjectPredicate::default(),
                                        reduction: QueryReduction::Count,
                                    },
                                    minimum: 1,
                                },
                            })
                        );
                    }
                    other => panic!("expected Lowered for event={event}, got {other:?}"),
                }
            }

            // `permanent_died` (without creature_subtype/exclude_source) remains Pending until promoted.
            for event in ["permanent_died"] {
                let ab = make_ability("battlefield", make_hq(event, "any_player", vec![]));
                assert!(
                    matches!(
                        classify_step_begin_w8(ctx, &ab),
                        StepBeginClassification::PendingNativeExtension { .. }
                    ),
                    "expected PendingNativeExtension for unsupported event={event}"
                );
            }
        });
    }

    #[test]
    fn lowers_werewolf_and_wave4_step_begin_upgrades() {
        with_ctx(6, |ctx| {
            // 1. previous_turn_spell_transform_condition
            for (mode_str, expected_mode) in [
                ("no_spells", PreviousTurnSpellMode::NoSpells),
                (
                    "one_player_two_or_more",
                    PreviousTurnSpellMode::OnePlayerTwoOrMore,
                ),
            ] {
                let ab = make_ability(
                    "battlefield",
                    json!({
                        "all": [
                            { "field": "step", "op": "eq", "value": "upkeep" },
                            {
                                "field": "previous_turn_spell_transform_condition",
                                "mode": mode_str,
                                "op": "eq",
                                "value": true
                            }
                        ]
                    }),
                );
                match classify_step_begin_w8(ctx, &ab) {
                    StepBeginClassification::Lowered(AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    }) => {
                        assert_eq!(
                            sub.intervening,
                            Some(InterveningCondition::Public {
                                condition: PublicCondition::PreviousTurnSpellCondition {
                                    mode: expected_mode,
                                },
                            })
                        );
                    }
                    other => panic!("expected Lowered PreviousTurnSpellCondition, got {other:?}"),
                }
            }
            let bad_mode = make_ability(
                "battlefield",
                json!({
                    "all": [
                        { "field": "step", "op": "eq", "value": "upkeep" },
                        {
                            "field": "previous_turn_spell_transform_condition",
                            "mode": "unknown",
                            "op": "eq",
                            "value": true
                        }
                    ]
                }),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &bad_mode),
                StepBeginClassification::Rejected(_)
            ));

            // 2. later_than_second_main_phase
            let second_main = make_ability(
                "battlefield",
                json!({
                    "all": [
                        { "field": "player", "op": "eq", "value": "$source.controller" },
                        { "field": "step", "op": "eq", "value": "main" },
                        { "field": "phase", "op": "eq", "value": "postcombat_main" },
                        { "field": "later_than_second_main_phase", "op": "ne", "value": true }
                    ]
                }),
            );
            match classify_step_begin_w8(ctx, &second_main) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.timing,
                        Timing::Step {
                            step: Step::PostcombatMain,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: true,
                        }
                    );
                }
                other => panic!("expected Lowered only_first_postcombat_main, got {other:?}"),
            }
            let bad_second_main_step = make_ability(
                "battlefield",
                json!({
                    "all": [
                        { "field": "step", "op": "eq", "value": "upkeep" },
                        { "field": "later_than_second_main_phase", "op": "ne", "value": true }
                    ]
                }),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &bad_second_main_step),
                StepBeginClassification::Rejected(_)
            ));

            // 3. typed card_arrived_graveyard with excluded_origin: "battlefield"
            let typed_gy = make_ability(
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
                            "event": "card_arrived_graveyard",
                            "excluded_origin": "battlefield",
                            "excluded_types": [],
                            "reduction": "count",
                            "relation": "controller",
                            "schema_version": 15,
                            "types_all": ["creature"],
                            "types_any": ["artifact", "enchantment"]
                        }
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &typed_gy) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::QuantityAtLeast {
                                subject: ConditionSubject::Source,
                                quantity: QueryQuantity {
                                    domain: QueryDomain::TurnHistory(
                                        TurnMetric::CardsArrivedGraveyard {
                                            scope: ZoneScope::Controller,
                                            from_battlefield_only: false,
                                            exclude_battlefield_origin: true,
                                            types_all: vec![CardType::Creature],
                                            types_any: vec![CardType::Artifact, CardType::Enchantment],
                                        }
                                    ),
                                    predicate: ObjectPredicate::default(),
                                    reduction: QueryReduction::Count,
                                },
                                minimum: 1,
                            },
                        })
                    );
                }
                other => panic!("expected Lowered typed CardsArrivedGraveyard, got {other:?}"),
            }
            let bad_excl_origin = make_ability(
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
                            "event": "card_arrived_graveyard",
                            "excluded_origin": "library",
                            "excluded_types": [],
                            "reduction": "count",
                            "relation": "controller",
                            "schema_version": 15,
                            "types_all": [],
                            "types_any": []
                        }
                    }),
                ),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &bad_excl_origin),
                StepBeginClassification::Rejected(_)
            ));
        });
    }

    #[test]
    fn opponent_has_more_lands_requires_upkeep_timing() {
        // Land Tax's captured trigger condition.
        let condition = json!({
            "all": [
                {"all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                ]},
                {
                    "condition": {
                        "amount": 1,
                        "counter_name": null,
                        "fact": "opponent_has_greater_metric",
                        "fact_parameter": "land_count",
                        "kind": "public_fact_at_least",
                        "predicate": null,
                        "quantity": null,
                        "schema_version": 4,
                    },
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                },
            ],
        });
        with_ctx(6, |ctx| {
            let upkeep = make_ability("battlefield", condition.clone());
            match classify_step_begin_w8(ctx, &upkeep) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::OpponentHasMoreLands)
                    );
                    assert_eq!(
                        sub.timing,
                        Timing::Step {
                            step: Step::Upkeep,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        }
                    );
                }
                other => panic!("expected Lowered OpponentHasMoreLands on upkeep, got {other:?}"),
            }

            // Non-upkeep step fails closed as PendingNativeExtension (matches subscriptions.rs).
            let mut end_condition = condition;
            end_condition["all"][0]["all"][1]["value"] = json!("end_step");
            let end_step = make_ability("battlefield", end_condition);
            match classify_step_begin_w8(ctx, &end_step) {
                StepBeginClassification::PendingNativeExtension { gaps, .. } => {
                    assert_eq!(
                        gaps,
                        vec![StepBeginGap::MissingPublicFact {
                            fact: "opponent_has_greater_metric".to_string(),
                            amount: 1,
                            fact_parameter: Some("land_count".to_string()),
                        }]
                    );
                }
                other => panic!(
                    "expected PendingNativeExtension for OpponentHasMoreLands on end_step, got {other:?}"
                ),
            }
        });
    }

    #[test]
    fn lowers_creature_spell_cast_typed_perm_gy_and_delirium() {
        with_ctx(6, |ctx| {
            // 1. Eshki Dragonclaw: creature + noncreature spell cast this turn.
            let eshki = make_ability(
                "battlefield",
                fpsc_wrap(
                    "beginning_combat",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "all",
                        "amount": null,
                        "counter_name": null,
                        "schema_version": 6,
                        "terms": [
                            {
                                "kind": "history_count_at_least",
                                "amount": 1,
                                "counter_name": null,
                                "schema_version": 8,
                                "history_query": {
                                    "event": "spell_cast",
                                    "excluded_types": [],
                                    "reduction": "count",
                                    "relation": "controller",
                                    "schema_version": 1,
                                    "types_all": ["creature"],
                                    "types_any": []
                                }
                            },
                            {
                                "kind": "history_count_at_least",
                                "amount": 1,
                                "counter_name": null,
                                "schema_version": 8,
                                "history_query": {
                                    "event": "spell_cast",
                                    "excluded_types": ["creature"],
                                    "reduction": "count",
                                    "relation": "controller",
                                    "schema_version": 1,
                                    "types_all": [],
                                    "types_any": []
                                }
                            }
                        ]
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &eshki) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::All {
                                conditions: vec![
                                    PublicCondition::QuantityAtLeast {
                                        subject: ConditionSubject::Source,
                                        quantity: QueryQuantity {
                                            domain: QueryDomain::TurnHistory(
                                                TurnMetric::CreatureSpellsCast {
                                                    scope: ZoneScope::Controller,
                                                }
                                            ),
                                            predicate: ObjectPredicate::default(),
                                            reduction: QueryReduction::Count,
                                        },
                                        minimum: 1,
                                    },
                                    PublicCondition::QuantityAtLeast {
                                        subject: ConditionSubject::Source,
                                        quantity: QueryQuantity {
                                            domain: QueryDomain::TurnHistory(
                                                TurnMetric::NoncreatureSpellsCast {
                                                    scope: ZoneScope::Controller,
                                                }
                                            ),
                                            predicate: ObjectPredicate::default(),
                                            reduction: QueryReduction::Count,
                                        },
                                        minimum: 1,
                                    },
                                ],
                            },
                        })
                    );
                }
                other => panic!("expected Lowered Creature+Noncreature SpellsCast, got {other:?}"),
            }

            // 2. Ichor Shade: artifact or creature put into graveyard from battlefield this turn.
            let ichor_shade = make_ability(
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
                            "event": "permanent_arrived_graveyard",
                            "excluded_types": [],
                            "reduction": "count",
                            "relation": "any_player",
                            "schema_version": 1,
                            "types_all": [],
                            "types_any": ["artifact", "creature"]
                        }
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &ichor_shade) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::QuantityAtLeast {
                                subject: ConditionSubject::Source,
                                quantity: QueryQuantity {
                                    domain: QueryDomain::TurnHistory(
                                        TurnMetric::CardsArrivedGraveyard {
                                            scope: ZoneScope::AllPlayers,
                                            from_battlefield_only: true,
                                            exclude_battlefield_origin: false,
                                            types_all: Vec::new(),
                                            types_any: vec![CardType::Artifact, CardType::Creature],
                                        }
                                    ),
                                    predicate: ObjectPredicate::default(),
                                    reduction: QueryReduction::Count,
                                },
                                minimum: 1,
                            },
                        })
                    );
                }
                other => panic!(
                    "expected Lowered typed permanent_arrived_graveyard, got {other:?}"
                ),
            }

            // 3. Delirium: controller_graveyard_distinct_card_types (Extricator of Sin).
            let delirium = make_ability(
                "battlefield",
                fpsc_wrap(
                    "upkeep",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "public_fact_at_least",
                        "amount": 4,
                        "counter_name": null,
                        "predicate": null,
                        "quantity": null,
                        "schema_version": 4,
                        "fact": "controller_graveyard_distinct_card_types",
                        "fact_parameter": null,
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &delirium) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::QuantityAtLeast {
                                subject: ConditionSubject::Source,
                                quantity: QueryQuantity {
                                    domain: QueryDomain::Graveyard {
                                        scope: ZoneScope::Controller,
                                    },
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Graveyard],
                                        ..ObjectPredicate::default()
                                    },
                                    reduction: QueryReduction::DistinctTypes,
                                },
                                minimum: 4,
                            },
                        })
                    );
                }
                other => panic!("expected Lowered Delirium condition, got {other:?}"),
            }
        });
    }

    #[test]
    fn lowers_w7_002_step_begin_slices_and_keeps_deferred_fail_closed() {
        with_ctx(6, |ctx| {
            // 1. Wrangler / Canyon Crab / Jem Lightfoote: spell_cast origin="hand"
            let no_hand_spell = make_ability(
                "battlefield",
                fpsc_wrap(
                    "end_step",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "history_count_at_most",
                        "amount": 0,
                        "counter_name": null,
                        "schema_version": 8,
                        "history_query": {
                            "event": "spell_cast",
                            "excluded_types": [],
                            "origin": "hand",
                            "reduction": "count",
                            "relation": "controller",
                            "schema_version": 2,
                            "types_all": [],
                            "types_any": []
                        }
                    }),
                ),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &no_hand_spell),
                StepBeginClassification::Lowered(_)
            ));

            // 2. Shadow of the Second Sun / Curse of the Bloody Tome: source_attached_player
            let curse = make_ability(
                "battlefield",
                json!({
                    "all": [
                        { "field": "step", "op": "eq", "value": "upkeep" },
                        { "field": "source_attached_player", "op": "eq", "value": "$context.player" }
                    ]
                }),
            );
            match classify_step_begin_w8(ctx, &curse) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.timing,
                        Timing::Step {
                            step: Step::Upkeep,
                            player: StepPlayer::AttachedPlayer,
                            only_first_postcombat_main: false,
                        }
                    );
                }
                other => panic!("expected Lowered AttachedPlayer, got {other:?}"),
            }

            // 3. Whirling Dervish / Dunerider Outlaw
            let dervish = make_ability(
                "battlefield",
                json!({
                    "all": [
                        { "field": "step", "op": "eq", "value": "end_step" },
                        {
                            "field": "fixed_public_state_condition",
                            "op": "truthy",
                            "value": true,
                            "condition": {
                                "kind": "source_dealt_damage_to_opponent_this_turn",
                                "require_combat": false,
                                "schema_version": 1
                            }
                        }
                    ]
                }),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &dervish),
                StepBeginClassification::Lowered(_)
            ));

            // 4. Cactuar, Jadar, Queen Marchesa, Sanguine Spy, Padeem, Might Makes Right, Doctor Strange, Wary Farmer, Defense of the Heart
            for ab in [
                make_ability(
                    "battlefield",
                    fpsc_wrap(
                        "end_step",
                        json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                        json!({"kind": "source_entered_before_this_turn", "amount": null, "counter_name": null, "schema_version": 1}),
                    ),
                ),
                make_ability(
                    "battlefield",
                    fpsc_wrap(
                        "end_step",
                        json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                        json!({"kind": "controller_creature_keyword_absence", "keyword": "decayed", "schema_version": 1}),
                    ),
                ),
                make_ability(
                    "battlefield",
                    json!({
                        "all": [
                            { "field": "player", "op": "eq", "value": "$source.controller" },
                            { "field": "step", "op": "eq", "value": "upkeep" },
                            { "field": "opposing_active_monarch", "op": "eq", "value": true }
                        ]
                    }),
                ),
                make_ability(
                    "battlefield",
                    fpsc_wrap(
                        "end_step",
                        json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                        json!({
                            "kind": "public_fact_at_least",
                            "amount": 5,
                            "counter_name": null,
                            "fact": "controller_graveyard_distinct_mana_values",
                            "fact_parameter": null,
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 4
                        }),
                    ),
                ),
                make_ability(
                    "battlefield",
                    fpsc_wrap(
                        "upkeep",
                        json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                        json!({
                            "kind": "public_fact_at_least",
                            "amount": 1,
                            "counter_name": null,
                            "fact": "controls_a_greatest_mana_value_artifact",
                            "fact_parameter": null,
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 4
                        }),
                    ),
                ),
                make_ability(
                    "battlefield",
                    fpsc_wrap(
                        "beginning_combat",
                        json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                        json!({
                            "kind": "public_fact_at_least",
                            "amount": 1,
                            "counter_name": null,
                            "fact": "controls_each_greatest_power_creature",
                            "fact_parameter": null,
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 4
                        }),
                    ),
                ),
                make_ability(
                    "battlefield",
                    json!({
                        "all": [
                            { "field": "step", "op": "eq", "value": "beginning_combat" },
                            {
                                "field": "fixed_public_state_condition",
                                "op": "truthy",
                                "value": true,
                                "condition": {
                                    "kind": "public_fact_at_least",
                                    "amount": 10,
                                    "counter_name": null,
                                    "fact": "controller_life_above_starting",
                                    "fact_parameter": null,
                                    "predicate": null,
                                    "quantity": null,
                                    "schema_version": 4
                                }
                            }
                        ]
                    }),
                ),
                make_ability(
                    "battlefield",
                    fpsc_wrap(
                        "end_step",
                        json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                        json!({
                            "kind": "public_fact_at_least",
                            "amount": 1,
                            "counter_name": null,
                            "fact": "controller_other_creatures_entered_this_turn",
                            "fact_parameter": null,
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 4
                        }),
                    ),
                ),
                make_ability(
                    "battlefield",
                    fpsc_wrap(
                        "upkeep",
                        json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                        json!({
                            "kind": "public_fact_at_least",
                            "amount": 3,
                            "counter_name": null,
                            "fact": "opponent_creature_count_maximum",
                            "fact_parameter": null,
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 4
                        }),
                    ),
                ),
                make_ability(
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
                                "event": "card_arrived_exile",
                                "excluded_types": [],
                                "reduction": "count",
                                "relation": "any_player",
                                "schema_version": 1,
                                "types_all": [],
                                "types_any": []
                            }
                        }),
                    ),
                ),
                make_ability(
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
                                "event": "permanent_arrived_hand",
                                "excluded_types": [],
                                "reduction": "count",
                                "relation": "controller",
                                "schema_version": 1,
                                "types_all": [],
                                "types_any": []
                            }
                        }),
                    ),
                ),
                make_ability(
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
                                "event": "permanent_counter_received",
                                "excluded_types": [],
                                "reduction": "count",
                                "relation": "any_player",
                                "schema_version": 8,
                                "source_only": true,
                                "types_all": [],
                                "types_any": []
                            }
                        }),
                    ),
                ),
                make_ability(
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
                                "creature_subtype": "human",
                                "event": "permanent_died",
                                "exclude_source": true,
                                "excluded_types": [],
                                "reduction": "count",
                                "relation": "controller",
                                "schema_version": 4,
                                "token": null,
                                "types_all": [],
                                "types_any": []
                            }
                        }),
                    ),
                ),
                make_ability(
                    "battlefield",
                    fpsc_wrap(
                        "beginning_combat",
                        json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                        json!({
                            "kind": "history_count_at_least",
                            "amount": 1,
                            "counter_name": null,
                            "schema_version": 8,
                            "history_query": {
                                "creature_subtype": "human",
                                "event": "permanent_entered",
                                "exclude_source": true,
                                "excluded_types": [],
                                "reduction": "count",
                                "relation": "controller",
                                "schema_version": 13,
                                "types_all": [],
                                "types_any": []
                            }
                        }),
                    ),
                ),
                make_ability(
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
                                "artifact_subtype": "food",
                                "event": "artifact_subtype_sacrificed",
                                "excluded_types": [],
                                "reduction": "count",
                                "relation": "controller",
                                "schema_version": 4,
                                "types_all": [],
                                "types_any": []
                            }
                        }),
                    ),
                ),
            ] {
                assert!(
                    matches!(classify_step_begin_w8(ctx, &ab), StepBeginClassification::Lowered(_)),
                    "expected Lowered for {:?}",
                    ab.event_condition
                );
            }

            // Deferred fail-closed checks:
            // a) actor-less `creature_counters_placed` stays PendingNativeExtension (Lord Jyscal Guado / Lasting Tarfire)
            let counters_placed = make_ability(
                "battlefield",
                json!({
                    "all": [
                        { "field": "step", "op": "eq", "value": "end_step" },
                        {
                            "field": "fixed_public_state_condition",
                            "op": "truthy",
                            "value": true,
                            "condition": {
                                "kind": "history_count_at_least",
                                "amount": 1,
                                "counter_name": null,
                                "schema_version": 8,
                                "history_query": {
                                    "event": "creature_counters_placed",
                                    "excluded_types": [],
                                    "reduction": "count",
                                    "relation": "controller",
                                    "schema_version": 10,
                                    "types_all": ["creature"],
                                    "types_any": []
                                }
                            }
                        }
                    ]
                }),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &counters_placed),
                StepBeginClassification::PendingNativeExtension { .. }
            ));

            // b) `controller_has_the_initiative` now lowers via PublicCondition::ControllerHasTheInitiative
            let initiative = make_ability(
                "battlefield",
                fpsc_wrap(
                    "end_step",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "public_fact_at_least",
                        "amount": 1,
                        "counter_name": null,
                        "fact": "controller_has_the_initiative",
                        "fact_parameter": null,
                        "predicate": null,
                        "quantity": null,
                        "schema_version": 4
                    }),
                ),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &initiative),
                StepBeginClassification::Lowered(_)
            ));
        });
    }

    #[test]
    fn lowers_w8_step_begin_env_initiative_monarch_advantage_sieges_rack_shrines() {
        with_ctx(6, |ctx| {
            // 1. controller_has_the_initiative (Imoen, Passageway Seer, Safana, Feywild Caretaker)
            let initiative = make_ability(
                "battlefield",
                fpsc_wrap(
                    "end_step",
                    json!({"field": "player", "op": "eq", "value": "$source.controller"}),
                    json!({
                        "kind": "public_fact_at_least",
                        "amount": 1,
                        "counter_name": null,
                        "fact": "controller_has_the_initiative",
                        "fact_parameter": null,
                        "predicate": null,
                        "quantity": null,
                        "schema_version": 4
                    }),
                ),
            );
            match classify_step_begin_w8(ctx, &initiative) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.timing,
                        Timing::Step {
                            step: Step::End,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        }
                    );
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::ControllerHasTheInitiative,
                        })
                    );
                }
                other => panic!("expected Lowered ControllerHasTheInitiative, got {other:?}"),
            }

            // 2. no_current_monarch (M'Baku, Jabari Chieftain)
            let mbaku = make_ability(
                "battlefield",
                json!({
                    "all": [
                        {"field": "player", "op": "eq", "value": "$source.controller"},
                        {"field": "step", "op": "eq", "value": "end_step"},
                        {"field": "no_current_monarch", "op": "eq", "value": true}
                    ]
                }),
            );
            match classify_step_begin_w8(ctx, &mbaku) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::NoCurrentMonarch,
                        })
                    );
                }
                other => panic!("expected Lowered NoCurrentMonarch, got {other:?}"),
            }

            // 3. opposing_end_step_permanent_advantage_v1 (Keeper of the Accord)
            for (metric, expected_type) in [
                ("creature_count", CardType::Creature),
                ("land_count", CardType::Land),
            ] {
                let keeper = make_ability(
                    "battlefield",
                    json!({
                        "all": [
                            {"field": "step", "op": "eq", "value": "end_step"},
                            {"field": "player", "op": "ne", "value": "$source.controller"},
                            {"field": "opposing_end_step_permanent_advantage_v1", "op": "eq", "value": metric}
                        ]
                    }),
                );
                match classify_step_begin_w8(ctx, &keeper) {
                    StepBeginClassification::Lowered(AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    }) => {
                        assert_eq!(
                            sub.timing,
                            Timing::Step {
                                step: Step::End,
                                player: StepPlayer::Controller(PlayerRelation::Opponent),
                                only_first_postcombat_main: false,
                            }
                        );
                        assert_eq!(
                            sub.intervening,
                            Some(InterveningCondition::Public {
                                condition: PublicCondition::ActivePlayerControlsMoreOfTypeThanController {
                                    card_type: expected_type,
                                },
                            })
                        );
                    }
                    other => panic!("expected Lowered Keeper ({metric}), got {other:?}"),
                }
            }
            // Reject opposing_end_step_permanent_advantage_v1 on non-opponent or non-end_step
            let bad_keeper = make_ability(
                "battlefield",
                json!({
                    "all": [
                        {"field": "step", "op": "eq", "value": "upkeep"},
                        {"field": "player", "op": "ne", "value": "$source.controller"},
                        {"field": "opposing_end_step_permanent_advantage_v1", "op": "eq", "value": "creature_count"}
                    ]
                }),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &bad_keeper),
                StepBeginClassification::Rejected(_)
            ));

            // 4. linked_entry_opponent_is_event_player (The Rack, Black Vise)
            let rack = make_ability(
                "battlefield",
                json!({
                    "all": [
                        {"field": "step", "op": "eq", "value": "upkeep"},
                        {"field": "linked_entry_opponent_is_event_player", "op": "truthy", "value": true}
                    ]
                }),
            );
            match classify_step_begin_w8(ctx, &rack) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.timing,
                        Timing::Step {
                            step: Step::Upkeep,
                            player: StepPlayer::ChosenOpponent,
                            only_first_postcombat_main: false,
                        }
                    );
                }
                other => panic!("expected Lowered ChosenOpponent, got {other:?}"),
            }

            // 5. source_annotation.chosen_faction (Citadel, Palace, Outpost Siege)
            let citadel = make_ability(
                "battlefield",
                json!({
                    "all": [
                        {"field": "player", "op": "ne", "value": "$source.controller"},
                        {"field": "step", "op": "eq", "value": "beginning_combat"},
                        {"field": "source_annotation.chosen_faction", "op": "eq", "value": "Dragons"}
                    ]
                }),
            );
            match classify_step_begin_w8(ctx, &citadel) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                }) => {
                    assert_eq!(
                        sub.intervening,
                        Some(InterveningCondition::Public {
                            condition: PublicCondition::SourceSiegeModeEquals {
                                mode: SiegeMode::Dragons,
                            },
                        })
                    );
                }
                other => panic!("expected Lowered Siege Dragons, got {other:?}"),
            }
            // Reject chosen_faction off-battlefield
            let bad_siege = make_ability(
                "graveyard",
                json!({
                    "all": [
                        {"field": "player", "op": "eq", "value": "$source.owner"},
                        {"field": "step", "op": "eq", "value": "upkeep"},
                        {"field": "source_annotation.chosen_faction", "op": "eq", "value": "Khans"}
                    ]
                }),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &bad_siege),
                StepBeginClassification::Rejected(_)
            ));

            // 6. Frontier Siege (step=main, phase in [precombat_main, postcombat_main])
            let frontier = make_ability(
                "battlefield",
                json!({
                    "all": [
                        {"field": "player", "op": "eq", "value": "$source.controller"},
                        {"field": "step", "op": "eq", "value": "main"},
                        {"field": "phase", "op": "in", "value": ["precombat_main", "postcombat_main"]},
                        {"field": "source_annotation.chosen_faction", "op": "eq", "value": "Khans"}
                    ]
                }),
            );
            match classify_step_begin_w8(ctx, &frontier) {
                StepBeginClassification::Lowered(AbilityKind::Triggered {
                    event: TriggerEvent::Subscriptions(subs),
                }) => {
                    assert_eq!(subs.len(), 2);
                    assert_eq!(
                        subs[0].timing,
                        Timing::Step {
                            step: Step::PrecombatMain,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        }
                    );
                    assert_eq!(
                        subs[1].timing,
                        Timing::Step {
                            step: Step::PostcombatMain,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        }
                    );
                    for sub in &subs {
                        assert_eq!(
                            sub.intervening,
                            Some(InterveningCondition::Public {
                                condition: PublicCondition::SourceSiegeModeEquals {
                                    mode: SiegeMode::Khans,
                                },
                            })
                        );
                    }
                }
                other => panic!("expected Lowered Frontier Siege multi-phase, got {other:?}"),
            }

            // 7. Shrines (event_subscriptions: step.begin upkeep + spell.cast color)
            for (color_code, expected_color) in [
                ("U", ManaColor::Blue),
                ("W", ManaColor::White),
                ("R", ManaColor::Red),
            ] {
                let shrine = make_ability(
                    "battlefield",
                    json!({
                        "event_subscriptions": [
                            {
                                "event": "step.begin",
                                "condition": {
                                    "all": [
                                        {"field": "player", "op": "eq", "value": "$source.controller"},
                                        {"field": "step", "op": "eq", "value": "upkeep"}
                                    ]
                                }
                            },
                            {
                                "event": "spell.cast",
                                "condition": {
                                    "all": [
                                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                                        {"field": "colors", "op": "contains_any", "value": [color_code]}
                                    ]
                                }
                            }
                        ]
                    }),
                );
                match classify_step_begin_w8(ctx, &shrine) {
                    StepBeginClassification::Lowered(AbilityKind::Triggered {
                        event: TriggerEvent::Subscriptions(subs),
                    }) => {
                        assert_eq!(subs.len(), 2);
                        assert!(matches!(
                            subs[0].timing,
                            Timing::Step {
                                step: Step::Upkeep,
                                player: StepPlayer::Controller(PlayerRelation::Controller),
                                only_first_postcombat_main: false,
                            }
                        ));
                        match &subs[1].timing {
                            Timing::SpellCast {
                                subject: SubjectRelation::Any,
                                predicate,
                                ..
                            } => {
                                assert_eq!(predicate.zones, vec![Zone::Stack]);
                                assert_eq!(
                                    predicate.controller,
                                    ControllerRelation::ContextController
                                );
                                assert_eq!(predicate.colors_any, vec![expected_color]);
                            }
                            other => panic!("expected SpellCast timing, got {other:?}"),
                        }
                    }
                    other => panic!("expected Lowered Shrine ({color_code}), got {other:?}"),
                }
            }
            // Reject malformed duplicate colors or unknown event in event_subscriptions
            let bad_shrine = make_ability(
                "battlefield",
                json!({
                    "event_subscriptions": [
                        {
                            "event": "step.begin",
                            "condition": {
                                "all": [
                                    {"field": "player", "op": "eq", "value": "$source.controller"},
                                    {"field": "step", "op": "eq", "value": "upkeep"}
                                ]
                            }
                        },
                        {
                            "event": "spell.cast",
                            "condition": {
                                "all": [
                                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                                    {"field": "colors", "op": "contains_any", "value": ["R", "R"]}
                                ]
                            }
                        }
                    ]
                }),
            );
            assert!(matches!(
                classify_step_begin_w8(ctx, &bad_shrine),
                StepBeginClassification::Rejected(_)
            ));
        });
    }

}
