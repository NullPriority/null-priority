//! Plan an ordinary priority window from the current native rules read.

use crate::fingerprint::write_value;
use crate::priority_submission_contract as contract;
use crate::{DecisionError, PriorityControl, PriorityDecisions, PriorityIssue};
use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json, value::RawValue};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Deserialize, Default)]
pub struct PriorityEpochs {
    pub stack: u64,
    pub draw: u64,
    pub action: u64,
    pub public: u64,
}

/// A read made after the rules owner stabilizes the battlefield and computes
/// the legal offers, land permissions and applicable seat hold.
#[derive(Deserialize)]
pub struct PriorityFrame {
    pub seat: String,
    pub revision: u64,
    pub event_sequence: u64,
    pub opportunity_sequence: u64,
    pub turn_sequence: u64,
    pub priority_epoch: u64,
    pub active_player: Option<String>,
    pub phase: String,
    pub step: String,
    pub held: bool,
    pub auto_pass_empty: bool,
    pub manual_main: bool,
    pub special_actions: bool,
    pub shared_rooms: bool,
    pub land_plays_remaining: usize,
    pub epochs: PriorityEpochs,
    pub stack: Vec<PriorityStackItem>,
    pub yield_policy: Box<RawValue>,
    pub optimization: BTreeMap<String, u64>,
}

#[derive(Deserialize, Serialize, PartialEq)]
pub struct PriorityStackItem {
    #[serde(rename = "ref")]
    reference: String,
    kind: String,
    controller: String,
    label: String,
    source_object_id: Option<String>,
    card_object_id: Option<String>,
    semantic_key: Option<String>,
    targets: Vec<Value>,
    modes: Vec<String>,
    x_value: Option<Value>,
}

#[derive(Deserialize, Default)]
#[serde(default)]
struct OfferCatalog {
    actions: Vec<BTreeMap<String, Value>>,
    cast: Vec<Value>,
    lands: Vec<Value>,
    abilities: Vec<Value>,
    mana_abilities: Vec<ManaOfferId>,
    special_actions: Vec<Value>,
    diagnostic: Value,
}

#[derive(Deserialize, PartialEq, Eq, Serialize)]
struct ManaOfferId {
    s: String,
    a: String,
    #[serde(flatten)]
    extra: BTreeMap<String, Value>,
}

#[derive(Deserialize, Default)]
#[serde(default)]
struct YieldPolicy {
    mode: YieldMode,
    stop_phase: Option<String>,
    stop_step: Option<String>,
    created_active_player: Option<String>,
    created_turn_sequence: u64,
    created_priority_epoch: u64,
    created_phase: Option<String>,
    created_step: Option<String>,
    stack_signature: Option<String>,
    created_stack_change_epoch: u64,
    created_draw_epoch: u64,
    created_action_change_epoch: u64,
    created_public_change_epoch: u64,
    created_land_plays_remaining: Option<usize>,
    action_signature: Option<String>,
}

#[derive(Deserialize, Default, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum YieldMode {
    #[default]
    None,
    UntilPublicChange,
    UntilMyTurn,
    AutoIfNoResponse,
}

#[derive(Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum WindowOutcome {
    PilotTaskIssued,
    SafeYield,
    PassOnlyAutoPass,
}

#[derive(Debug)]
pub enum PriorityWindowPlanError {
    InvalidCatalog,
    InvalidPolicy,
    CounterOverflow,
    Decision(DecisionError),
}

pub struct PriorityWindowPlan {
    pub outcome: WindowOutcome,
    pub yield_invalidation: Option<&'static str>,
    pub yield_policy: Box<RawValue>,
    pub optimization: BTreeMap<String, u64>,
    pub opportunity: Value,
    pub decisions: PriorityDecisions,
}

/// Decide whether the stabilized window needs a pilot or can pass. Automatic
/// outcomes return without consuming priority. The enclosing game owner
/// advances the round after recording the opportunity.
pub fn plan_priority_window(
    frame: &PriorityFrame,
    offers: &RawValue,
    control: PriorityControl<'_>,
    decisions: &PriorityDecisions,
) -> Result<PriorityWindowPlan, PriorityWindowPlanError> {
    if decisions.pending().is_some() {
        return Err(PriorityWindowPlanError::Decision(
            DecisionError::PendingDecision,
        ));
    }
    if !control.actor_in_game || frame.seat.is_empty() {
        return Err(PriorityWindowPlanError::Decision(
            DecisionError::Unauthorized,
        ));
    }
    let hints: OfferCatalog =
        serde_json::from_str(offers.get()).map_err(|_| PriorityWindowPlanError::InvalidCatalog)?;
    let policy: YieldPolicy = serde_json::from_str(frame.yield_policy.get())
        .map_err(|_| PriorityWindowPlanError::InvalidPolicy)?;
    let meaningful = !hints.cast.is_empty()
        || !hints.lands.is_empty()
        || !hints.abilities.is_empty()
        || (frame.special_actions && !hints.special_actions.is_empty());
    let action_signature = hints.action_signature()?;
    let yield_invalidation = policy.invalidation(frame, &action_signature, meaningful)?;
    let manual_active_main = frame.manual_main
        && frame.active_player.as_deref() == Some(&frame.seat)
        && frame.stack.is_empty()
        && matches!(frame.phase.as_str(), "precombat_main" | "postcombat_main")
        && frame.step == "main";
    let outcome = if frame.auto_pass_empty && !meaningful && !frame.held && !manual_active_main {
        WindowOutcome::PassOnlyAutoPass
    } else if policy.mode != YieldMode::None && yield_invalidation.is_none() && !frame.held {
        WindowOutcome::SafeYield
    } else {
        WindowOutcome::PilotTaskIssued
    };

    let mut optimization = frame.optimization.clone();
    for name in contract::OPTIMIZATION_KEYS {
        optimization.entry((*name).into()).or_default();
    }
    increase(&mut optimization, "priority_windows_considered")?;
    if !frame.stack.is_empty() {
        increase(
            &mut optimization,
            if meaningful || frame.held {
                "stack_interaction_windows_created"
            } else {
                "stack_interaction_windows_auto_passed"
            },
        )?;
    }
    if let Some(reason) = yield_invalidation {
        increase(
            &mut optimization,
            &format!("yields_invalidated_by_{reason}"),
        )?;
    }
    let mut decisions = decisions.clone();
    match outcome {
        WindowOutcome::PassOnlyAutoPass => {
            increase(&mut optimization, "pass_only_windows_skipped")?;
            increase(&mut optimization, "suppressed_empty_windows")?;
        }
        WindowOutcome::SafeYield => increase(&mut optimization, "yield_covered_windows")?,
        WindowOutcome::PilotTaskIssued => issue(frame, offers, control, &mut decisions)?,
    }
    let opportunity = frame.opportunity(
        &hints,
        &action_signature,
        &outcome,
        yield_invalidation,
        &decisions,
    )?;
    let yield_policy = if yield_invalidation.is_some() {
        RawValue::from_string(contract::DEFAULT_YIELD.into()).expect("generated default is JSON")
    } else {
        frame.yield_policy.clone()
    };
    Ok(PriorityWindowPlan {
        outcome,
        yield_invalidation,
        yield_policy,
        optimization,
        opportunity,
        decisions,
    })
}

impl YieldPolicy {
    fn invalidation(
        &self,
        frame: &PriorityFrame,
        action_signature: &str,
        meaningful: bool,
    ) -> Result<Option<&'static str>, PriorityWindowPlanError> {
        if self.mode == YieldMode::None {
            return Ok(None);
        }
        let seat_turn = frame.active_player.as_deref() == Some(&frame.seat);
        let reached_stop = self.stop_phase.as_ref() == Some(&frame.phase)
            && self
                .stop_step
                .as_ref()
                .is_none_or(|step| step == &frame.step);
        let changed_main = matches!(frame.phase.as_str(), "precombat_main" | "postcombat_main")
            && (self.created_phase.as_ref() != Some(&frame.phase)
                || self.created_step.as_deref() != Some("main"));
        if reached_stop
            || (seat_turn
                && (self.mode == YieldMode::UntilMyTurn
                    || self.created_active_player.as_ref() != Some(&frame.seat)
                    || self.created_turn_sequence != frame.turn_sequence
                    || self.created_priority_epoch != frame.priority_epoch
                    || changed_main))
        {
            return Ok(Some("phase"));
        }
        if self.stack_signature.as_deref() != Some(frame.stack_signature()?.as_str())
            || self.created_stack_change_epoch != frame.epochs.stack
        {
            return Ok(Some("stack"));
        }
        if self.created_draw_epoch != frame.epochs.draw {
            return Ok(Some("draw"));
        }
        if self.created_action_change_epoch != frame.epochs.action {
            return Ok(Some("action_change"));
        }
        if self.created_public_change_epoch != frame.epochs.public {
            return Ok(Some("public_change"));
        }
        if self.created_land_plays_remaining != Some(frame.land_plays_remaining)
            || self.action_signature.as_deref() != Some(action_signature)
            || (self.mode == YieldMode::AutoIfNoResponse && meaningful)
        {
            return Ok(Some("action_change"));
        }
        Ok(None)
    }
}

impl OfferCatalog {
    fn action_signature(&self) -> Result<String, PriorityWindowPlanError> {
        let mut ordinary_mana = BTreeSet::new();
        for mana in &self.mana_abilities {
            let wire =
                serde_json::to_value(mana).map_err(|_| PriorityWindowPlanError::InvalidCatalog)?;
            if !self.abilities.contains(&wire) {
                ordinary_mana.insert(format!("activate:{}:{}", mana.s, mana.a));
            }
        }
        let mut facts = Vec::new();
        for action in &self.actions {
            let id = action
                .get("id")
                .and_then(Value::as_str)
                .ok_or(PriorityWindowPlanError::InvalidCatalog)?;
            if matches!(id, "pass" | "concede") || ordinary_mana.contains(id) {
                continue;
            }
            let stable: BTreeMap<_, _> = action
                .iter()
                .filter(|(key, _)| !contract::IGNORED_OFFER_FIELDS.contains(&key.as_str()))
                .collect();
            facts.push(canonical(&stable)?);
        }
        facts.sort_unstable();
        let value = format!(
            r#"{{"actions":[{}],"algorithm":"meaningful-action-signature/v1"}}"#,
            facts.join(",")
        );
        Ok(hash(value.as_bytes()))
    }

    fn meaningful_ids(&self) -> Vec<&str> {
        self.actions
            .iter()
            .filter_map(|action| {
                let id = action.get("id")?.as_str()?;
                let kind = action.get("kind").and_then(Value::as_str);
                let meaningful = !matches!(id, "pass" | "concede")
                    && kind != Some("mana")
                    && (kind != Some("activate")
                        || self.abilities.iter().any(|ability| {
                            ability.get("s") == action.get("source")
                                && ability.get("a") == action.get("ability")
                        }));
                meaningful.then_some(id)
            })
            .collect()
    }
}

impl PriorityFrame {
    fn stack_signature(&self) -> Result<String, PriorityWindowPlanError> {
        let content: Vec<_> = self.stack.iter().map(|item| json!({
            "ref": item.reference, "kind": item.kind, "controller": item.controller,
            "source": item.source_object_id, "card": item.card_object_id, "semantic": item.semantic_key,
            "targets": item.targets, "modes": item.modes, "x": item.x_value,
        })).collect();
        Ok(hash(canonical(&content)?.as_bytes()))
    }

    fn opportunity(
        &self,
        hints: &OfferCatalog,
        action_signature: &str,
        outcome: &WindowOutcome,
        yield_invalidation: Option<&str>,
        decisions: &PriorityDecisions,
    ) -> Result<Value, PriorityWindowPlanError> {
        let ids = hints.meaningful_ids();
        let diagnostic = match &hints.diagnostic {
            Value::Null => json!({}),
            other => other.clone(),
        };
        let sequence = self
            .opportunity_sequence
            .checked_add(1)
            .ok_or(PriorityWindowPlanError::CounterOverflow)?;
        let mut row = json!({
            "sequence":sequence, "revision":self.revision, "event_sequence":self.event_sequence,
            "turn_sequence":self.turn_sequence, "active_player":self.active_player, "phase":self.phase,
            "step":self.step, "priority_epoch":self.priority_epoch, "seat":self.seat,
            "action_signature":action_signature, "action_signature_algorithm":"meaningful-action-signature/v1",
            "meaningful_action_ids":ids, "meaningful_action_count":ids.len(), "meaningful_actions_exist":!ids.is_empty(),
            "pilot_task_issued":*outcome == WindowOutcome::PilotTaskIssued, "safe_yield_covered":*outcome == WindowOutcome::SafeYield,
            "pass_only_auto_pass":*outcome == WindowOutcome::PassOnlyAutoPass, "ordered_plan_covered":false,
            "incorrectly_suppressed":false, "outcome":outcome, "yield_invalidated_by":yield_invalidation, "diagnostic":diagnostic,
        });
        if let Some(decision) = decisions.pending() {
            row["decision_id"] = json!(decision.id());
        }
        Ok(row)
    }
}

fn issue(
    frame: &PriorityFrame,
    hints: &RawValue,
    control: PriorityControl<'_>,
    decisions: &mut PriorityDecisions,
) -> Result<(), PriorityWindowPlanError> {
    let stack: Vec<_> = frame
        .stack
        .iter()
        .rev()
        .map(|item| {
            json!({
                "id":item.reference, "label":item.label, "controller":item.controller,
            })
        })
        .collect();
    let payload = json!({
        "stack":stack, "legal":hints,
        "yield_modes":std::iter::once("none").chain(contract::YIELD_MODES.iter().copied()).collect::<Vec<_>>(),
    });
    let allowed = if frame.shared_rooms {
        contract::PRIORITY_ACTIONS_WITH_ROOMS
    } else {
        contract::PRIORITY_ACTIONS
    };
    decisions
        .issue(PriorityIssue {
            actor: &frame.seat,
            revision: frame.revision,
            allowed_actions: allowed.iter().map(|name| (*name).into()).collect(),
            payload: serde_json::value::to_raw_value(&payload)
                .map_err(|_| PriorityWindowPlanError::InvalidCatalog)?,
            control,
        })
        .map_err(PriorityWindowPlanError::Decision)
}

fn canonical(value: &impl Serialize) -> Result<String, PriorityWindowPlanError> {
    let raw = serde_json::value::to_raw_value(value)
        .map_err(|_| PriorityWindowPlanError::InvalidCatalog)?;
    let mut text = String::new();
    write_value(&mut text, &raw).map_err(|_| PriorityWindowPlanError::InvalidCatalog)?;
    Ok(text)
}

fn hash(bytes: &[u8]) -> String {
    digest(&SHA256, bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn increase(counts: &mut BTreeMap<String, u64>, name: &str) -> Result<(), PriorityWindowPlanError> {
    let count = counts.entry(name.into()).or_default();
    *count = count
        .checked_add(1)
        .ok_or(PriorityWindowPlanError::CounterOverflow)?;
    Ok(())
}
