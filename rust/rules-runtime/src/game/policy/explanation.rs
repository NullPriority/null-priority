//! Opt-in private diagnostics from a single pass through the policy.
//! No observations, raw slot values, card IDs or hidden state are retained.
//! Ranks are strategic preferences, not legality claims or probabilities.
use super::{Policy, priority::PriorityScore};
use serde::Serialize;

/// A scored candidate in a local decision. Compare only within a stage and slot.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct DecisionDetail {
    pub stage: &'static str,
    pub slot: Option<usize>,
    pub candidate: usize,
    pub score: i64,
    pub selected: bool,
    pub reason: &'static str,
}

impl DecisionDetail {
    pub(super) fn new(
        stage: &'static str,
        candidate: usize,
        score: i64,
        selected: bool,
        reason: &'static str,
    ) -> Self {
        Self {
            stage,
            slot: None,
            candidate,
            score,
            selected,
            reason,
        }
    }
    pub(super) fn in_slot(mut self, slot: usize) -> Self {
        self.slot = Some(slot);
        self
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct OfferTrace {
    /// Original order in the actor's decision, even after ranking.
    pub index: usize,
    pub score: Option<i32>,
    pub rank: Option<usize>,
    pub tie_break: Option<u64>,
    pub status: &'static str,
    pub reason: &'static str,
    priority: Option<PriorityScore>,
    pub route: Option<&'static str>,
}

/// A non-strategic record of a proposed command. Game submission publishes it
/// only after acceptance. Manually calling Policy::choose records a proposal.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct DecisionTrace {
    pub version: u16,
    pub chosen_index: usize,
    pub offers: Vec<OfferTrace>,
    pub quote_calls: usize,
    pub details: Vec<DecisionDetail>,
}

impl DecisionTrace {
    pub(super) fn new() -> Self {
        Self {
            version: 1,
            chosen_index: 0,
            offers: Vec::new(),
            quote_calls: 0,
            details: Vec::new(),
        }
    }
    pub(super) fn push(&mut self, score: Assessment, tie_break: Option<u64>) {
        self.offers.push(OfferTrace {
            index: self.offers.len(),
            score: score.value,
            rank: None,
            tie_break,
            status: if score.value.is_some() {
                "untried"
            } else {
                "excluded"
            },
            reason: score.reason,
            priority: score.priority,
            route: None,
        });
    }
}

/// No extra probes for untried offers. Quote and selection paths can spend a
/// bounded budget, so a second pass could describe a different choice.
#[derive(Default)]
pub(super) struct Attempt {
    pub(super) route: &'static str,
    pub(super) details: Vec<DecisionDetail>,
}

impl Attempt {
    pub(super) fn route(attempt: &mut Option<&mut Self>, name: &'static str) {
        if let Some(a) = attempt {
            a.route = name;
        }
    }
}

pub(super) struct Assessment {
    pub(super) value: Option<i32>,
    reason: &'static str,
    priority: Option<PriorityScore>,
}

impl Assessment {
    pub(super) fn fixed(value: i32, reason: &'static str) -> Self {
        Self {
            value: Some(value),
            reason,
            priority: None,
        }
    }
    pub(super) fn skip(reason: &'static str) -> Self {
        Self {
            value: None,
            reason,
            priority: None,
        }
    }
    pub(super) fn strategic(score: Option<PriorityScore>) -> Self {
        match score {
            None => Self::skip("no_strategic_score"),
            Some(p) => Self {
                value: Some(p.total),
                reason: p.reason,
                priority: Some(p),
            },
        }
    }
}

impl Policy {
    /// Opt in for this pilot only. Never sent to the table or saved in a checkpoint.
    pub fn enable_decision_trace(&mut self) {
        self.trace_enabled = true;
    }
    pub fn disable_decision_trace(&mut self) {
        self.trace_enabled = false;
        self.clear_decision_trace();
    }
    pub(in crate::game) fn clear_decision_trace(&mut self) {
        self.last_trace = None;
    }
    pub fn take_decision_trace(&mut self) -> Option<DecisionTrace> {
        self.last_trace.take().map(|t| *t)
    }
}
