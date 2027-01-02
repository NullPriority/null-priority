//! Plan an ordinary priority window from the current native rules read.

use crate::checkpoint_io::sha256_hex;
use crate::fingerprint::write_value;
use crate::priority_submission_contract as contract;
use crate::{DecisionError, PriorityControl, PriorityDecisions, PriorityIssue};
use _np_rules_native::priority::{window as neutral, yield_policy as typed};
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
    pub step_occurrence: u64,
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
struct LegacyYieldPolicy {
    mode: YieldMode,
    stop_phase: Option<String>,
    stop_step: Option<String>,
    created_active_player: Option<String>,
    created_turn_sequence: u64,
    created_priority_epoch: u64,
    expires_turn_sequence: Option<u64>,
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
    let policy: LegacyYieldPolicy = serde_json::from_str(frame.yield_policy.get())
        .map_err(|_| PriorityWindowPlanError::InvalidPolicy)?;
    let meaningful = !hints.cast.is_empty()
        || !hints.lands.is_empty()
        || !hints.abilities.is_empty()
        || (frame.special_actions && !hints.special_actions.is_empty());
    let action_signature = hints.action_signature()?;
    let (outcome, yield_invalidation) = classify_window(
        frame,
        &hints,
        &policy,
        control,
        &action_signature,
        meaningful,
    )?;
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
    sha256_hex(bytes)
}

fn increase(counts: &mut BTreeMap<String, u64>, name: &str) -> Result<(), PriorityWindowPlanError> {
    let count = counts.entry(name.into()).or_default();
    *count = count
        .checked_add(1)
        .ok_or(PriorityWindowPlanError::CounterOverflow)?;
    Ok(())
}

fn classify_window(
    frame: &PriorityFrame,
    hints: &OfferCatalog,
    policy: &LegacyYieldPolicy,
    control: PriorityControl<'_>,
    action_signature: &str,
    meaningful: bool,
) -> Result<(WindowOutcome, Option<&'static str>), PriorityWindowPlanError> {
    let step =
        decode_step(&frame.phase, &frame.step).ok_or(PriorityWindowPlanError::InvalidPolicy)?;
    let mode = match policy.mode {
        YieldMode::None => typed::YieldMode::None,
        YieldMode::UntilPublicChange => typed::YieldMode::UntilPublicChange,
        YieldMode::UntilMyTurn => typed::YieldMode::UntilMyTurn,
        YieldMode::AutoIfNoResponse => typed::YieldMode::AutoIfNoResponse,
    };
    let scope = typed::ControlScope {
        seat: frame.seat.as_str(),
        actor: control
            .controller
            .filter(|value| !value.is_empty())
            .unwrap_or(&frame.seat),
        timeline_generation: 0,
        occupant_generation: 0,
        control_generation: 0,
    };
    let owner_turn = frame.active_player.as_deref() == Some(scope.seat);
    let active = frame
        .active_player
        .iter()
        .map(String::as_str)
        .collect::<Vec<_>>();
    let members = [scope.seat];
    let ids = hints.meaningful_ids();
    let offers = hints
        .actions
        .iter()
        .map(|action| {
            let id = action
                .get("id")
                .and_then(Value::as_str)
                .ok_or(PriorityWindowPlanError::InvalidCatalog)?;
            let meaning = match id {
                "pass" => neutral::OfferMeaning::Pass,
                "concede" => neutral::OfferMeaning::Concede,
                id if meaningful && ids.contains(&id) => neutral::OfferMeaning::Meaningful,
                _ => neutral::OfferMeaning::<()>::OrdinaryMana,
            };
            Ok(neutral::OfferFact { id, meaning })
        })
        .collect::<Result<Vec<_>, PriorityWindowPlanError>>()?;
    if meaningful
        && !offers
            .iter()
            .any(|offer| matches!(offer.meaning, neutral::OfferMeaning::Meaningful))
    {
        return Err(PriorityWindowPlanError::InvalidCatalog);
    }
    let holds = neutral::HoldSettings {
        scope,
        preserve_empty: frame.held,
        stops: Vec::new(),
        seat_stops: Vec::new(),
        pass_turn: None,
    };
    let phase = policy.created_phase.as_deref().and_then(decode_phase);
    let stop_phase = policy.stop_phase.as_deref().and_then(decode_phase);
    let converted = typed::YieldPolicy {
        mode,
        stop_phase,
        stop_step: policy
            .stop_phase
            .as_deref()
            .zip(policy.stop_step.as_deref())
            .and_then(|(phase, step)| {
                let step = decode_step(phase, step)?;
                Some(if step == typed::Step::CombatDamage {
                    typed::YieldStopStep::EitherCombatDamage
                } else {
                    typed::YieldStopStep::Exact(step)
                })
            }),
        created_active_player: policy.created_active_player.as_deref(),
        created_turn_sequence: policy.created_turn_sequence,
        created_priority_epoch: policy.created_priority_epoch,
        expires_turn_sequence: policy.expires_turn_sequence,
        created_phase: phase,
        created_step: policy
            .created_phase
            .as_deref()
            .zip(policy.created_step.as_deref())
            .and_then(|(phase, step)| decode_step(phase, step)),
        created_stack_change_epoch: policy.created_stack_change_epoch,
        created_draw_epoch: policy.created_draw_epoch,
        created_action_change_epoch: policy.created_action_change_epoch,
        created_public_change_epoch: policy.created_public_change_epoch,
        created_land_plays_remaining: policy.created_land_plays_remaining,
        action_signature: policy.action_signature.as_deref().and_then(signature_bytes),
        stack_signature: policy.stack_signature.as_deref().and_then(signature_bytes),
        ..typed::YieldPolicy::default()
    };
    let action =
        signature_bytes(action_signature).ok_or(PriorityWindowPlanError::InvalidCatalog)?;
    let stack = if mode == typed::YieldMode::None {
        [0; 32]
    } else {
        signature_bytes(&frame.stack_signature()?).ok_or(PriorityWindowPlanError::InvalidPolicy)?
    };
    let plan = neutral::plan_window(
        &neutral::WindowFacts {
            boundary: neutral::WindowBoundary::<_, u64>::Ready { members: &members },
            position: typed::YieldWindow {
                scope,
                time: typed::WindowTime {
                    revision: frame.revision,
                    event_sequence: frame.event_sequence,
                    opportunity_sequence: frame.opportunity_sequence,
                    turn: typed::TurnClock {
                        turn_sequence: frame.turn_sequence,
                        step_occurrence: frame.step_occurrence,
                        step,
                    },
                    priority_epoch: frame.priority_epoch,
                },
                active_player: frame.active_player.as_deref(),
                holder_on_active_turn: owner_turn,
                epochs: typed::ChangeEpochs {
                    stack: frame.epochs.stack,
                    draw: frame.epochs.draw,
                    action: frame.epochs.action,
                    public: frame.epochs.public,
                },
                land_plays_remaining: frame.land_plays_remaining,
                action_signature: &action,
                stack_signature: &stack,
            },
            active_turn_members: &active,
            next_turn: neutral::NextTurn::NoTurn,
            stack_waiting: !frame.stack.is_empty(),
            offers: &offers,
        },
        neutral::WindowPolicies {
            rules: neutral::WindowRules {
                auto_pass_empty: frame.auto_pass_empty,
                manual_main: if frame.manual_main {
                    neutral::ManualMain::AllowExplicitYield
                } else {
                    neutral::ManualMain::Disabled
                },
            },
            holds: Some(&holds),
            yielded: neutral::YieldInput::VerifiedLegacy(&converted),
        },
    )
    .map_err(|_| PriorityWindowPlanError::InvalidPolicy)?;
    use neutral::Disposition;
    let outcome = match plan.outcome {
        Disposition::Issue(_) => WindowOutcome::PilotTaskIssued,
        Disposition::AutoEmpty => WindowOutcome::PassOnlyAutoPass,
        Disposition::ConsentedYield => WindowOutcome::SafeYield,
        _ => return Err(PriorityWindowPlanError::InvalidPolicy),
    };
    let invalidation = match plan.yield_invalidation {
        None => None,
        Some(reason) => Some(match reason {
            typed::YieldInvalidation::Authority | typed::YieldInvalidation::ActionChange => {
                "action_change"
            }
            typed::YieldInvalidation::Phase => "phase",
            typed::YieldInvalidation::Stack => "stack",
            typed::YieldInvalidation::Draw => "draw",
            typed::YieldInvalidation::PublicChange => "public_change",
            // The stock protocol has no names for explicit native lifetime limits.
            typed::YieldInvalidation::HandChange | typed::YieldInvalidation::TurnExpired => {
                return Err(PriorityWindowPlanError::InvalidPolicy);
            }
        }),
    };
    Ok((outcome, invalidation))
}

pub(crate) fn is_lower_hex(value: &str, width: usize) -> bool {
    value.len() == width
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn signature_bytes(value: &str) -> Option<[u8; 32]> {
    if !is_lower_hex(value, 64) {
        return None;
    }
    let mut output = [0; 32];
    for (index, byte) in output.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&value[index * 2..index * 2 + 2], 16).ok()?;
    }
    Some(output)
}

fn decode_phase(phase: &str) -> Option<typed::Phase> {
    use typed::Phase::*;
    Some(match phase {
        "opening" => Opening,
        "beginning" => Beginning,
        "precombat_main" => PrecombatMain,
        "combat" => Combat,
        "postcombat_main" => PostcombatMain,
        "ending" => Ending,
        _ => return None,
    })
}

fn decode_step(phase: &str, step: &str) -> Option<typed::Step> {
    use typed::Step::*;
    let step = match step {
        "untap" => Untap,
        "upkeep" => Upkeep,
        "draw" => Draw,
        "main" if phase == "precombat_main" => PrecombatMain,
        "main" if phase == "postcombat_main" => PostcombatMain,
        "beginning_combat" => BeginningCombat,
        "declare_attackers" => DeclareAttackers,
        "declare_blockers" => DeclareBlockers,
        "first_strike_damage" => FirstStrikeDamage,
        "combat_damage" => CombatDamage,
        "end_combat" => EndCombat,
        "end_step" => End,
        "cleanup" => Cleanup,
        _ => return None,
    };
    (decode_phase(phase) == Some(step.phase())).then_some(step)
}

#[cfg(test)]
mod tests {
    use super::*;

    const LIVE: PriorityControl<'static> = PriorityControl {
        actor_in_game: true,
        controller: None,
    };

    fn base_frame() -> PriorityFrame {
        serde_json::from_value(json!({
            "seat": "B",
            "revision": 4,
            "event_sequence": 8,
            "opportunity_sequence": 2,
            "turn_sequence": 3,
            "step_occurrence": 4,
            "priority_epoch": 5,
            "active_player": "A",
            "phase": "precombat_main",
            "step": "main",
            "held": false,
            "auto_pass_empty": false,
            "manual_main": true,
            "special_actions": true,
            "shared_rooms": false,
            "land_plays_remaining": 1,
            "epochs": {"stack": 0, "draw": 0, "action": 0, "public": 0},
            "stack": [],
            "yield_policy": {"mode": "none"},
            "optimization": {},
        }))
        .unwrap()
    }

    #[test]
    fn yield_policy_covers_safe_window_and_expires_on_all_triggers() {
        let pass =
            RawValue::from_string(r#"{"actions":[{"id":"pass","action":"pass"}]}"#.into()).unwrap();
        let decisions = PriorityDecisions::new(10);
        let mut frame = base_frame();
        let initial = plan_priority_window(&frame, &pass, LIVE, &decisions).unwrap();
        let action_sig = initial.opportunity["action_signature"].clone();
        let empty_stack_hash = sha256_hex(b"[]");

        frame.yield_policy = serde_json::value::to_raw_value(&json!({
            "mode": "until_public_change",
            "stack_signature": empty_stack_hash,
            "action_signature": action_sig,
            "created_land_plays_remaining": 1,
        }))
        .unwrap();
        assert_eq!(
            plan_priority_window(&frame, &pass, LIVE, &decisions)
                .unwrap()
                .outcome,
            WindowOutcome::SafeYield
        );

        // Epoch triggers expire yield and reset policy mode to "none".
        for (reason, epochs) in [
            ("stack", (1, 0, 0, 0)),
            ("draw", (0, 1, 0, 0)),
            ("action_change", (0, 0, 1, 0)),
            ("public_change", (0, 0, 0, 1)),
        ] {
            (
                frame.epochs.stack,
                frame.epochs.draw,
                frame.epochs.action,
                frame.epochs.public,
            ) = epochs;
            let plan = plan_priority_window(&frame, &pass, LIVE, &decisions).unwrap();
            assert_eq!(plan.outcome, WindowOutcome::PilotTaskIssued);
            assert_eq!(plan.yield_invalidation, Some(reason));
            assert_eq!(
                serde_json::from_str::<Value>(plan.yield_policy.get()).unwrap()["mode"],
                "none"
            );
        }
        frame.epochs = PriorityEpochs::default();

        // Land play change expires yield.
        frame.land_plays_remaining = 0;
        let land_plan = plan_priority_window(&frame, &pass, LIVE, &decisions).unwrap();
        assert_eq!(land_plan.yield_invalidation, Some("action_change"));
        frame.land_plays_remaining = 1;

        // Combat damage stop matches both first_strike_damage and combat_damage, not declare_blockers.
        frame.yield_policy = serde_json::value::to_raw_value(&json!({
            "mode": "until_public_change",
            "stop_phase": "combat",
            "stop_step": "combat_damage",
            "stack_signature": empty_stack_hash,
            "action_signature": action_sig,
            "created_land_plays_remaining": 1,
        }))
        .unwrap();
        frame.phase = "combat".into();
        frame.step = "declare_blockers".into();
        assert_eq!(
            plan_priority_window(&frame, &pass, LIVE, &decisions)
                .unwrap()
                .outcome,
            WindowOutcome::SafeYield
        );
        for stop_step in ["first_strike_damage", "combat_damage"] {
            frame.step = stop_step.into();
            let stop_plan = plan_priority_window(&frame, &pass, LIVE, &decisions).unwrap();
            assert_eq!(stop_plan.outcome, WindowOutcome::PilotTaskIssued);
            assert_eq!(stop_plan.yield_invalidation, Some("phase"));
        }

        // until_my_turn expires when active_player becomes the holder seat.
        frame.phase = "precombat_main".into();
        frame.step = "main".into();
        frame.active_player = Some("B".into());
        frame.yield_policy = serde_json::value::to_raw_value(&json!({
            "mode": "until_my_turn",
            "stack_signature": empty_stack_hash,
            "action_signature": action_sig,
            "created_land_plays_remaining": 1,
        }))
        .unwrap();
        let turn_plan = plan_priority_window(&frame, &pass, LIVE, &decisions).unwrap();
        assert_eq!(turn_plan.outcome, WindowOutcome::PilotTaskIssued);
        assert_eq!(turn_plan.yield_invalidation, Some("phase"));

        // auto_if_no_response yields on pass-only and wakes on meaningful offers.
        frame.active_player = Some("A".into());
        frame.yield_policy = serde_json::value::to_raw_value(&json!({
            "mode": "auto_if_no_response",
            "stack_signature": empty_stack_hash,
            "action_signature": action_sig,
            "created_land_plays_remaining": 1,
        }))
        .unwrap();
        assert_eq!(
            plan_priority_window(&frame, &pass, LIVE, &decisions)
                .unwrap()
                .outcome,
            WindowOutcome::SafeYield
        );
        let meaningful = RawValue::from_string(
            r#"{"actions":[{"id":"pass","action":"pass"},{"id":"cast:C1","action":"cast","kind":"cast"}],"cast":["C1"]}"#.into(),
        )
        .unwrap();
        let wake = plan_priority_window(&frame, &meaningful, LIVE, &decisions).unwrap();
        assert_eq!(wake.outcome, WindowOutcome::PilotTaskIssued);
        assert_eq!(wake.yield_invalidation, Some("action_change"));
    }

    #[test]
    fn empty_controller_normalized_and_eliminated_actor_rejected() {
        let pass =
            RawValue::from_string(r#"{"actions":[{"id":"pass","action":"pass"}]}"#.into()).unwrap();
        let decisions = PriorityDecisions::new(0);
        let frame = base_frame();
        let out = PriorityControl {
            actor_in_game: false,
            controller: None,
        };
        assert!(matches!(
            plan_priority_window(&frame, &pass, out, &decisions),
            Err(PriorityWindowPlanError::Decision(DecisionError::Unauthorized))
        ));

        let empty_ctrl = PriorityControl {
            actor_in_game: true,
            controller: Some(""),
        };
        let plan = plan_priority_window(&frame, &pass, empty_ctrl, &decisions).unwrap();
        assert_eq!(plan.outcome, WindowOutcome::PilotTaskIssued);
    }

    #[test]
    fn expires_turn_sequence_is_not_silently_ignored() {
        let pass =
            RawValue::from_string(r#"{"actions":[{"id":"pass","action":"pass"}]}"#.into()).unwrap();
        let decisions = PriorityDecisions::new(10);
        let mut frame = base_frame();
        let initial = plan_priority_window(&frame, &pass, LIVE, &decisions).unwrap();
        let action_sig = initial.opportunity["action_signature"].clone();
        let empty_stack_hash = sha256_hex(b"[]");
        frame.yield_policy = serde_json::value::to_raw_value(&json!({
            "mode": "until_public_change",
            "stack_signature": empty_stack_hash,
            "action_signature": action_sig,
            "created_land_plays_remaining": 1,
            "expires_turn_sequence": 4,
        }))
        .unwrap();
        assert_eq!(
            plan_priority_window(&frame, &pass, LIVE, &decisions)
                .unwrap()
                .outcome,
            WindowOutcome::SafeYield
        );
        frame.turn_sequence = 4;
        assert!(matches!(
            plan_priority_window(&frame, &pass, LIVE, &decisions),
            Err(PriorityWindowPlanError::InvalidPolicy)
        ));
    }
}
