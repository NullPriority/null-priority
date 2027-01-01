//! Deterministic headless decisions over the same seat-limited view as a client.

#[cfg(test)]
mod test_support;

mod announcement_choices;
mod burn;
mod checkpoint;
mod choices;
mod combat;
mod explanation;
mod opening;
mod strategy;
use explanation::{Assessment, Attempt};
pub use explanation::{DecisionDetail, DecisionTrace, OfferTrace};
mod continuations;
mod interaction;
mod library;
mod paid_intent;
mod priority;

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub use checkpoint::{ExpectedPolicy, IncompatiblePolicy, PolicyCheckpoint};

use _np_rules_native::game::actions::PaymentQuote;
use _np_rules_native::game::artifacts::{CardType, Keyword};
use _np_rules_native::game::combat::declaration_slot_id;
use _np_rules_native::game::state::{ObjectRef, SeatId};
use _np_rules_native::game::view::{CardView, Observation};
use _np_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceSlot, ChoiceValue, Command, Decision, Error, ErrorCode, Offer,
    PaymentQuoteRequest, Selection, Target, Viewer,
};

const MAX_OPTIONS: usize = 65_536;
const MAX_OPTIONAL_ACTIVATIONS_PER_TURN: usize = 16;
const MAX_ADVICE_OPERATIONS: usize = 128;

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub enum PolicyVersion {
    #[serde(rename = "bounded-aggro-v1")]
    V1,
    #[default]
    #[serde(rename = "bounded-aggro-v1.1")]
    V1_1,
    #[serde(rename = "bounded-tactics-v2")]
    V2,
    #[serde(rename = "bounded-tactics-v3")]
    V3,
    #[serde(rename = "bounded-context-v4")]
    V4,
    #[serde(rename = "bounded-continuations-v5")]
    V5,
    #[serde(rename = "bounded-combinations-v6")]
    V6,
    #[serde(rename = "bounded-combat-v7")]
    V7,
    #[serde(rename = "bounded-strategy-v8")]
    V8,
    #[serde(rename = "bounded-pressure-v9")]
    V9,
    #[serde(rename = "bounded-initiative-v10")]
    V10,
    #[serde(rename = "bounded-tempo-v11")]
    V11,
    #[serde(rename = "bounded-defense-v12")]
    V12,
    #[serde(rename = "bounded-adaptive-v13")]
    V13,
    #[serde(rename = "bounded-threat-v14")]
    V14,
    #[serde(rename = "bounded-curve-v15")]
    V15,
    #[serde(rename = "bounded-development-v16")]
    V16,
    #[serde(rename = "bounded-resources-v17")]
    V17,
    #[serde(rename = "bounded-commanders-v18")]
    V18,
    #[serde(rename = "bounded-match-v19")]
    V19,
    #[serde(rename = "bounded-colors-v20")]
    V20,
    #[serde(rename = "bounded-curve-colors-v21")]
    V21,
    #[serde(rename = "bounded-equipment-v22")]
    V22,
}

impl PolicyVersion {
    pub const fn id(self) -> &'static str {
        match self {
            Self::V1 => "bounded-aggro-v1",
            Self::V1_1 => "bounded-aggro-v1.1",
            Self::V2 => "bounded-tactics-v2",
            Self::V3 => "bounded-tactics-v3",
            Self::V4 => "bounded-context-v4",
            Self::V5 => "bounded-continuations-v5",
            Self::V6 => "bounded-combinations-v6",
            Self::V7 => "bounded-combat-v7",
            Self::V8 => "bounded-strategy-v8",
            Self::V9 => "bounded-pressure-v9",
            Self::V10 => "bounded-initiative-v10",
            Self::V11 => "bounded-tempo-v11",
            Self::V12 => "bounded-defense-v12",
            Self::V13 => "bounded-adaptive-v13",
            Self::V14 => "bounded-threat-v14",
            Self::V15 => "bounded-curve-v15",
            Self::V16 => "bounded-development-v16",
            Self::V17 => "bounded-resources-v17",
            Self::V18 => "bounded-commanders-v18",
            Self::V19 => "bounded-match-v19",
            Self::V20 => "bounded-colors-v20",
            Self::V21 => "bounded-curve-colors-v21",
            Self::V22 => "bounded-equipment-v22",
        }
    }

    fn uses_curve(self) -> bool {
        matches!(
            self,
            Self::V15
                | Self::V16
                | Self::V17
                | Self::V18
                | Self::V19
                | Self::V20
                | Self::V21
                | Self::V22
        )
    }

    pub fn from_id(id: &str) -> Option<Self> {
        [
            Self::V1,
            Self::V1_1,
            Self::V2,
            Self::V3,
            Self::V4,
            Self::V5,
            Self::V6,
            Self::V7,
            Self::V8,
            Self::V9,
            Self::V10,
            Self::V11,
            Self::V12,
            Self::V13,
            Self::V14,
            Self::V15,
            Self::V16,
            Self::V17,
            Self::V18,
            Self::V19,
            Self::V20,
            Self::V21,
            Self::V22,
        ]
        .into_iter()
        .find(|version| version.id() == id)
    }

    // Capabilities inherited by later pilots. A strategy-specific choice
    // (e.g. reserving a flying blocker) still checks its own preset.
    const fn level(self) -> u8 {
        match self {
            Self::V1 | Self::V1_1 => 1,
            Self::V2 => 2,
            Self::V3 => 3,
            Self::V4 => 4,
            Self::V5 => 5,
            Self::V6 => 6,
            Self::V7 => 7,
            Self::V8 => 8,
            Self::V9 => 9,
            Self::V10 => 10,
            Self::V11 => 11,
            // Isolate blocker selection against the V8 reference.
            Self::V12 => 8,
            Self::V13
            | Self::V14
            | Self::V15
            | Self::V16
            | Self::V17
            | Self::V18
            | Self::V19
            | Self::V20
            | Self::V21
            | Self::V22 => 11,
        }
    }

    pub fn tracks_decision_counts(self) -> bool {
        self.level() >= 4
    }
}

pub use _np_rules_native::game::pilot::{PilotError, PolicyStop};

pub struct PolicyPick {
    trace: Option<Box<DecisionTrace>>,
    pub(crate) command: Command,
    mulligan: bool,
    activation: Option<(u64, ActivationUse)>,
    decision_counts: Option<DecisionCounts>,
}

/// Pending policy memory, applied by the game only after command acceptance.
pub struct PolicyUpdate {
    trace: Option<Box<DecisionTrace>>,
    mulligan: bool,
    activation: Option<(u64, ActivationUse)>,
    decision_counts: Option<DecisionCounts>,
}

fn split_pick(pick: PolicyPick) -> (Command, PolicyUpdate) {
    let PolicyPick {
        trace,
        command,
        mulligan,
        activation,
        decision_counts,
    } = pick;
    (
        command,
        PolicyUpdate {
            trace,
            mulligan,
            activation,
            decision_counts,
        },
    )
}

/// Diagnostic counters for accepted V4 decisions in this live policy.
#[derive(Clone, Copy, Default, Debug, Serialize)]
pub struct DecisionCounts {
    pub issued_offers: usize,
    pub strategically_ranked_offers: usize,
    pub quote_calls: usize,
}

impl DecisionCounts {
    pub fn add(&mut self, other: Self) {
        self.issued_offers = self.issued_offers.saturating_add(other.issued_offers);
        self.strategically_ranked_offers = self
            .strategically_ranked_offers
            .saturating_add(other.strategically_ranked_offers);
        self.quote_calls = self.quote_calls.saturating_add(other.quote_calls);
    }
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct ActivationUse {
    source: ObjectRef,
    ability: String,
    produces_mana: bool,
}

/// Mutable strategy memory is local to one seat and never contains a game or catalog.
pub struct Policy {
    trace_enabled: bool,
    last_trace: Option<Box<DecisionTrace>>,
    seat: SeatId,
    version: PolicyVersion,
    tie_state: u64,
    mulligans: u8,
    activation_turn: u64,
    activations: Vec<ActivationUse>,
    decision_counts: Option<Box<DecisionCounts>>,
}

impl Policy {
    pub fn new(seat: SeatId, game_seed: u64) -> Self {
        Self::with_version(seat, game_seed, PolicyVersion::default())
    }

    pub fn with_version(seat: SeatId, game_seed: u64, version: PolicyVersion) -> Self {
        Self {
            seat,
            version,
            trace_enabled: false,
            last_trace: None,
            tie_state: mix(game_seed ^ u64::from(seat.0) ^ 0xa6d1_399e_78d3_b4c7),
            mulligans: 0,
            activation_turn: 0,
            activations: Vec::new(),
            decision_counts: version
                .tracks_decision_counts()
                .then(|| Box::new(DecisionCounts::default())),
        }
    }

    /// Start an offline comparison at the same seat and public strategy memory.
    /// The returned pilot has independent diagnostics. No snapshot, deck,
    /// opponent state or future command is provided to its ranker. Do not use
    /// this in place of the separately versioned checkpoint restore path.
    pub fn fork_for_comparison(&self, version: PolicyVersion) -> Option<Self> {
        let compatible = |v: PolicyVersion| v.level() >= 7;
        if self.version != version && !(compatible(self.version) && compatible(version)) {
            return None;
        }
        let mut fork = Self::with_version(self.seat, 0, version);
        fork.tie_state = self.tie_state;
        fork.mulligans = self.mulligans;
        fork.activation_turn = self.activation_turn;
        fork.activations.clone_from(&self.activations);
        Some(fork)
    }

    pub fn seat(&self) -> SeatId {
        self.seat
    }

    pub(super) fn needs_opening_plan(&self) -> bool {
        self.version.uses_curve()
    }

    pub(super) fn adaptive(&self) -> bool {
        self.needs_opening_plan() || matches!(self.version, PolicyVersion::V13 | PolicyVersion::V14)
    }

    fn offer_strategy(&self, view: &Observation) -> PolicyVersion {
        if !self.adaptive() {
            return self.version;
        }
        if view.damage_plan() {
            PolicyVersion::V11
        } else {
            PolicyVersion::V8
        }
    }

    pub(super) fn needs_commander_advice(&self) -> bool {
        matches!(
            self.version,
            PolicyVersion::V18
                | PolicyVersion::V19
                | PolicyVersion::V20
                | PolicyVersion::V21
                | PolicyVersion::V22
        )
    }

    pub(super) fn needs_color_advice(&self) -> bool {
        matches!(
            self.version,
            PolicyVersion::V20 | PolicyVersion::V21 | PolicyVersion::V22
        )
    }

    pub(super) fn equip_commanders(&self) -> bool {
        self.version == PolicyVersion::V22
    }

    pub(super) fn price_opening_colors(&self) -> bool {
        self.version == PolicyVersion::V21
    }

    pub(super) fn needs_resource_advice(&self) -> bool {
        matches!(
            self.version,
            PolicyVersion::V17
                | PolicyVersion::V19
                | PolicyVersion::V20
                | PolicyVersion::V21
                | PolicyVersion::V22
        )
    }

    pub(super) fn needs_pressure_advice(&self) -> bool {
        self.version.level() >= 9
    }
    pub(super) fn needs_initiative(&self) -> bool {
        self.version.level() >= 10
    }

    pub fn needs_action_advice(&self) -> bool {
        self.version.level() >= 2
    }

    pub fn needs_tactical_advice(&self) -> bool {
        self.version.level() >= 3
    }

    pub fn needs_continuation_advice(&self) -> bool {
        self.version.tracks_decision_counts()
    }

    pub fn needs_extended_continuations(&self) -> bool {
        self.version.level() >= 5
    }

    pub fn needs_factorized_advice(&self) -> bool {
        self.version.level() >= 6
    }

    pub fn decision_counts(&self) -> Option<DecisionCounts> {
        self.decision_counts.as_deref().copied()
    }

    fn activation_history(&self, turn: u64) -> &[ActivationUse] {
        if turn == self.activation_turn {
            &self.activations
        } else {
            &[]
        }
    }

    fn cannot_repeat(
        used: &[ActivationUse],
        source: ObjectRef,
        ability: &str,
    ) -> Option<&'static str> {
        if used.len() >= MAX_OPTIONAL_ACTIVATIONS_PER_TURN {
            Some("activation_budget")
        } else if used
            .iter()
            .any(|a| a.source == source && a.ability == ability)
        {
            Some("already_activated")
        } else {
            None
        }
    }

    /// Cheap proof of the unique ranked action, before materializing every
    /// zone. Preserve the ordered offer trace and use normal submission.
    pub(super) fn pass_if_forced(
        &self,
        decision: &Decision,
        turn: u64,
        plain_mana: impl Fn(&Offer) -> bool,
    ) -> Option<PolicyPick> {
        if !self.needs_tactical_advice()
            || decision.actor != self.seat
            || decision.kind != _np_rules_native::game::wire::DecisionKind::Priority
        {
            return None;
        }
        check_budget(decision).ok()?;
        let mut pass = None;
        for offer in &decision.offers {
            match &offer.action {
                Action::Pass if offer.choices.is_empty() && pass.is_none() => pass = Some(offer.id),
                Action::Concede | Action::UndoMana { .. } => {}
                // Tactical pilots already form prices automatically. Only
                // ordinary, unambiguous mana offers can be ignored here.
                Action::Activate { .. } if plain_mana(offer) => {}
                _ => return None,
            }
        }
        let pass = pass?;
        let mut trace = self.trace_enabled.then(|| Box::new(DecisionTrace::new()));
        if let Some(t) = &mut trace {
            for (i, offer) in decision.offers.iter().enumerate() {
                match &offer.action {
                    Action::Pass => {
                        t.push(Assessment::fixed(0, "pass"), Some(self.tie_state));
                        t.chosen_index = i;
                        t.offers[i].rank = Some(0);
                        t.offers[i].status = "chosen";
                        t.offers[i].route = Some("selection");
                    }
                    Action::Activate { source, ability } => {
                        let skip =
                            Self::cannot_repeat(self.activation_history(turn), *source, ability)
                                .unwrap_or("no_strategic_score");
                        t.push(Assessment::skip(skip), None);
                    }
                    Action::Concede => t.push(Assessment::skip("no_concession"), None),
                    Action::UndoMana { .. } => t.push(Assessment::skip("no_mana_undo"), None),
                    _ => return None,
                }
            }
        }
        Some(PolicyPick {
            trace,
            command: Command {
                pilot: self.seat,
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: pass,
                selection: Selection::default(),
            },
            mulligan: false,
            activation: None,
            decision_counts: self.needs_continuation_advice().then_some(DecisionCounts {
                issued_offers: decision.offers.len(),
                strategically_ranked_offers: 1,
                quote_calls: 0,
            }),
        })
    }

    pub fn choose(&mut self, view: &Observation) -> Result<Option<Command>, PolicyStop> {
        self.clear_decision_trace();
        Ok(self.propose(view)?.map(|pick| self.record(pick)))
    }

    pub(crate) fn propose(&self, view: &Observation) -> Result<Option<PolicyPick>, PolicyStop> {
        self.pick(view, |_, offer, mut attempt| {
            if self.needs_extended_continuations() {
                if continuations::resolution_payment(offer) || paid_intent::nonprinted_route(offer)
                {
                    Attempt::route(&mut attempt, "requires_authority_quote");
                    return Ok(None);
                }
                if let Some(selection) =
                    continuations::selection(view, self.seat, offer, self.needs_factorized_advice())
                {
                    Attempt::route(&mut attempt, "continuation");
                    return Ok(selection);
                }
            }
            if self.needs_continuation_advice() {
                if let Some(library_choice) = library::selection(view, self.seat, offer) {
                    Attempt::route(&mut attempt, "library");
                    return Ok(library_choice);
                }
                if paid_intent::requires_quote(offer) {
                    Attempt::route(&mut attempt, "requires_authority_quote");
                    return Ok(None);
                }
            }
            Attempt::route(&mut attempt, "selection");
            Ok(self.selection(view, offer, attempt.map(|a| &mut a.details)))
        })
    }

    pub(crate) fn propose_with_quote(
        &self,
        view: &Observation,
        mut quote: impl FnMut(&PaymentQuoteRequest) -> Result<PaymentQuote, Error>,
    ) -> Result<Option<PolicyPick>, PilotError> {
        let mut budget = paid_intent::QuoteBudget::default();
        let mut pick = self.pick(view, |decision, offer, mut attempt| {
            if self.needs_extended_continuations() {
                if continuations::resolution_payment(offer) {
                    Attempt::route(&mut attempt, "resolution_payment");
                    return paid_intent::select_resolution_payment(
                        view,
                        self.seat,
                        decision,
                        offer,
                        &mut budget,
                        &mut quote,
                    );
                }
                if let Some(selection) =
                    continuations::selection(view, self.seat, offer, self.needs_factorized_advice())
                {
                    Attempt::route(&mut attempt, "continuation");
                    return Ok(selection);
                }
            }
            if let Some(library_choice) = library::selection(view, self.seat, offer) {
                Attempt::route(&mut attempt, "library");
                return Ok(library_choice);
            }
            if paid_intent::requires_quote(offer)
                || self.needs_extended_continuations() && paid_intent::nonprinted_route(offer)
                || self.needs_factorized_advice() && paid_intent::requires_factorized_quote(offer)
            {
                Attempt::route(&mut attempt, "paid_intent");
                return paid_intent::select(
                    view,
                    self.seat,
                    decision,
                    offer,
                    self.needs_extended_continuations(),
                    self.needs_factorized_advice(),
                    &mut budget,
                    &mut quote,
                );
            }
            Attempt::route(&mut attempt, "selection");
            Ok(self.selection(view, offer, attempt.map(|a| &mut a.details)))
        })?;
        if let Some(counts) = pick.as_mut().and_then(|pick| pick.decision_counts.as_mut()) {
            counts.quote_calls = budget.calls();
        }
        if let Some(trace) = pick.as_mut().and_then(|p| p.trace.as_mut()) {
            trace.quote_calls = budget.calls();
        }
        Ok(pick)
    }

    fn pick<E: From<PolicyStop>>(
        &self,
        view: &Observation,
        mut select: impl FnMut(&Decision, &Offer, Option<&mut Attempt>) -> Result<Option<Selection>, E>,
    ) -> Result<Option<PolicyPick>, E> {
        #[cfg(feature = "native-profile")]
        let _profile = _np_rules_native::game::profile::scope("policy.choose");

        if view.viewer != Viewer::Seat(self.seat) {
            return Err(PolicyStop::WrongViewer.into());
        }
        let Some(decision) = &view.decision else {
            return Ok(None);
        };
        if decision.actor != self.seat || decision.revision != view.revision {
            return Err(PolicyStop::WrongViewer.into());
        }
        check_budget(decision)?;
        let mut trace = self.trace_enabled.then(|| Box::new(DecisionTrace::new()));
        let mut offers = Vec::new();
        for (index, offer) in decision.offers.iter().enumerate() {
            let assessment = self.score(view, offer);
            let tie = assessment
                .value
                .map(|_| self.public_tie(view, &offer.action));
            if let (Some(value), Some(key)) = (assessment.value, tie) {
                offers.push((value, key, index, offer));
            }
            if let Some(t) = &mut trace {
                t.push(assessment, tie);
            }
        }
        let decision_counts = self.needs_continuation_advice().then(|| DecisionCounts {
            issued_offers: decision.offers.len(),
            strategically_ranked_offers: offers.len(),
            quote_calls: 0,
        });
        offers.sort_by_key(|(score, tie, ..)| std::cmp::Reverse((*score, *tie)));
        if let Some(t) = &mut trace {
            for (rank, (_, _, index, _)) in offers.iter().enumerate() {
                t.offers[*index].rank = Some(rank);
            }
        }
        for (_, _, index, offer) in offers {
            let mut attempt = Attempt::default();
            let selected = select(decision, offer, self.trace_enabled.then_some(&mut attempt))?;
            if let Some(t) = &mut trace {
                t.offers[index].route = Some(attempt.route);
                t.offers[index].status = if selected.is_some() {
                    "chosen"
                } else {
                    "unselectable"
                };
                if selected.is_some() {
                    t.chosen_index = index;
                    t.details = attempt.details;
                }
            }
            if let Some(selection) = selected {
                let activation = match &offer.action {
                    Action::Activate { source, ability } => Some((
                        view.turn.number,
                        ActivationUse {
                            source: *source,
                            ability: ability.clone(),
                            produces_mana: choices::has_mana_output(offer),
                        },
                    )),
                    _ => None,
                };
                return Ok(Some(PolicyPick {
                    trace,
                    command: Command {
                        pilot: self.seat,
                        expected_revision: decision.revision,
                        decision_id: decision.id,
                        offer_id: offer.id,
                        selection,
                    },
                    mulligan: matches!(offer.action, Action::Mulligan),
                    activation,
                    decision_counts,
                }));
            }
        }
        if self.needs_extended_continuations() {
            let slots: Vec<String> = decision
                .offers
                .iter()
                .flat_map(|offer| &offer.choices)
                .map(|slot| slot.id.clone())
                .take(8)
                .collect();
            if !slots.is_empty() {
                return Err(PolicyStop::UnsupportedGrant(slots).into());
            }
        }
        Err(PolicyStop::UnsupportedDecision.into())
    }

    pub(crate) fn record(&mut self, pick: PolicyPick) -> Command {
        let (command, update) = split_pick(pick);
        self.record_update(update);
        command
    }

    fn record_update(&mut self, update: PolicyUpdate) {
        self.last_trace = update.trace;
        self.tie_state = mix(self.tie_state);
        if update.mulligan {
            self.mulligans = self.mulligans.saturating_add(1);
        }
        if let Some((turn, activation)) = update.activation {
            if self.activation_turn != turn {
                self.activation_turn = turn;
                self.activations.clear();
            }
            self.activations.push(activation);
        }
        if let Some((totals, selection)) = self.decision_counts.as_mut().zip(update.decision_counts) {
            totals.add(selection);
        }
    }

    fn public_tie(&self, view: &Observation, action: &Action) -> u64 {
        let source = match action {
            Action::PlayLand { source } | Action::Cast { source, .. } => Some(*source),
            Action::Activate { source, .. } if self.needs_action_advice() => Some(*source),
            _ => None,
        };
        let definition = source
            .and_then(|reference| view.visible_card(reference))
            .and_then(|card| card.definition.as_deref())
            .unwrap_or_default();
        definition
            .bytes()
            .fold(self.tie_state, |seed, byte| mix(seed ^ u64::from(byte)))
    }

    fn score(&self, view: &Observation, offer: &Offer) -> Assessment {
        use Assessment as A;
        match offer.action {
            Action::Keep => A::fixed(100, "keep"),
            Action::Mulligan => {
                let Some(me) = view.player(self.seat) else {
                    return A::skip("seat_unavailable");
                };
                if self.needs_opening_plan()
                    && let Some(plan) = &view.opening_plan()
                {
                    if self.version == PolicyVersion::V16
                        && let Some(decision) = opening::development(plan, self.mulligans)
                    {
                        return decision;
                    }
                    if self.price_opening_colors()
                        && self.mulligans == 0
                        && !plan.duel
                        && plan.free_redraws > 0
                        && (2..=5).contains(&plan.lands)
                        && view.missing_opening_color()
                    {
                        return A::fixed(103, "free_redraw_missing_color");
                    }
                    return opening::assess(plan, self.mulligans);
                }
                if self.mulligans != 0 {
                    A::skip("already_mulliganed")
                } else if me.hand.is_empty() {
                    A::skip("empty_hand")
                } else {
                    opening_assessment(
                        self.version,
                        view.players.len(),
                        me.hand.len(),
                        land_count(&me.hand),
                    )
                }
            }
            Action::PlayLand { .. }
                if self.needs_color_advice() && view.funding_lands().contains(&offer.id) =>
            {
                A::fixed(91, "land_unlocks_development")
            }
            Action::PlayLand { .. } => A::fixed(90, "land_development"),
            Action::Cast { .. } if self.needs_extended_continuations() => {
                if self.version.level() >= 8
                    && let Some(assessment) =
                        strategy::rank(view, self.seat, offer, self.offer_strategy(view))
                {
                    return assessment;
                }
                let base = priority::extended_cast_score(
                    view,
                    self.seat,
                    offer,
                    self.needs_factorized_advice(),
                );
                if self.offer_strategy(view).level() >= 10 {
                    A::strategic(priority::development(
                        view,
                        self.seat,
                        offer,
                        base,
                        self.offer_strategy(view) == PolicyVersion::V11,
                    ))
                } else {
                    A::strategic(base)
                }
            }
            Action::Cast { .. } if self.needs_continuation_advice() => {
                A::strategic(priority::contextual_cast_score(view, self.seat, offer))
            }
            Action::Cast { .. } if self.needs_action_advice() => A::strategic(
                priority::cast_score(view, self.seat, offer, self.needs_tactical_advice()),
            ),
            Action::Cast { .. } if view.stack.is_empty() => A::fixed(70, "empty_stack_cast"),
            Action::Cast { .. } => A::fixed(-10, "prefer_pass_on_stack"),
            Action::DeclareAttackers => A::fixed(100, "declare_attackers"),
            Action::DeclareBlockers => A::fixed(100, "declare_blockers"),
            Action::AssignCombatDamage => A::fixed(100, "assign_damage"),
            Action::CommanderZone { .. } => A::fixed(100, "commander_zone"),
            Action::Choose => A::fixed(100, "resolve_choice"),
            Action::ChooseTriggerTargets { .. } if self.needs_action_advice() => {
                A::fixed(100, "trigger_targets")
            }
            Action::Pass => A::fixed(0, "pass"),
            Action::Activate {
                source,
                ref ability,
            } if self.needs_action_advice() => {
                let used = self.activation_history(view.turn.number);
                if let Some(reason) = Self::cannot_repeat(used, source, ability) {
                    return A::skip(reason);
                }
                if self.version.level() >= 8
                    && let Some(assessment) =
                        strategy::rank(view, self.seat, offer, self.offer_strategy(view))
                {
                    return assessment;
                }
                if self.needs_resource_advice()
                    && let Some(reason) = priority::retain_mana_source(view, self.seat, offer)
                {
                    return A::skip(reason);
                }
                A::strategic(
                    self.needs_extended_continuations()
                        .then(|| {
                            priority::extended_grant_value(
                                view,
                                self.seat,
                                offer,
                                self.needs_factorized_advice(),
                            )
                        })
                        .flatten()
                        .or_else(|| {
                            priority::activation_score(
                                view,
                                self.seat,
                                offer,
                                used.iter().any(|row| row.produces_mana),
                                self.needs_tactical_advice(),
                            )
                        }),
                )
            }
            Action::Activate { .. } | Action::ExileForLater { .. } | Action::TurnFaceUp { .. } | Action::UnlockRoom { .. } | Action::ChooseTriggerTargets { .. } => {
                A::skip("no_action_advice")
            }
            Action::UndoMana { .. } => A::skip("no_mana_undo"),
            Action::Concede => A::skip("no_concession"),
        }
    }

    fn selection(
        &self,
        view: &Observation,
        offer: &Offer,
        mut details: Option<&mut Vec<DecisionDetail>>,
    ) -> Option<Selection> {
        if self.version.level() >= 8
            && offer.action == Action::DeclareAttackers
            && view.attack_bands().is_empty()
            && let Some(plan) =
                combat::plan_attack(view, self.seat, offer, self.version, details.as_deref_mut())
        {
            return Some(plan);
        }
        if (self.version == PolicyVersion::V12 || self.adaptive())
            && offer.action == Action::DeclareBlockers
            && let Some(plan) = combat::plan_blocks(view, self.seat, offer, details.as_deref_mut())
        {
            return Some(plan);
        }
        if self.version.level() >= 7
            && offer.action == Action::DeclareBlockers
            && view.attack_bands().is_empty()
            && let Some(rescue) =
                combat::prevent_lethal(view, self.seat, offer, details.as_deref_mut())
        {
            return Some(rescue);
        }
        // Each branch is optional in isolation, but the discard requires
        // exactly one complete branch. Use only the actor's issued values.
        if matches!(offer.action, Action::Choose)
            && let Some(qualifying) = find_slot(offer, "alternative_discard_qualifying")
        {
            let fallback = find_slot(offer, "selection_cards")?;
            if offer.choices.len() != 2 || qualifying.min != 0 || qualifying.max != 1
                || fallback.min != 0 || fallback.max <= 1
                || usize::from(fallback.max) > fallback.options.len()
                || qualifying.options.is_empty()
                || qualifying.options.iter().any(|option| {
                    choice_object(option).is_none() || !fallback.options.contains(option)
                })
            {
                return None;
            }
            return Some(Selection { choices: vec![ChoiceInput {
                slot: qualifying.id.clone(),
                values: lowest_value_options(view, self.seat, qualifying, 1),
            }] });
        }
        let mut selected = Selection::default();
        let mut blocked = BTreeSet::new();
        for (slot_index, slot) in offer.choices.iter().enumerate() {
            let mut values = match offer.action {
                Action::DeclareAttackers => {
                    self.attack(view, slot, slot_index, details.as_deref_mut())
                }
                Action::DeclareBlockers => self.block(view, slot, &mut blocked),
                Action::AssignCombatDamage => damage_amount(slot).map(|amount| vec![amount])?,
                Action::CommanderZone { .. } => option(slot, "command")
                    .or_else(|| forced_value(slot))
                    .into_iter()
                    .collect(),
                Action::Choose if slot.id == "battle_protector" => {
                    self.battle_protector(view, slot)
                }
                Action::Choose if slot.id == "soulbond_partner" => {
                    self.soulbond_partner(view, slot)
                }
                Action::Choose if slot.id == "selection_cards" => {
                    selection_cards_fallback(view, self.seat, slot)
                }
                Action::Choose if slot.id == "entry_color" || slot.id == "effect_mana_color" => {
                    continuations::entry_color(view, self.seat, slot)
                        .or_else(|| slot.options.first().cloned())
                        .into_iter()
                        .collect()
                }
                Action::Choose if slot.id == "entry_life" => option(slot, "enter_tapped")
                    .or_else(|| forced_value(slot))
                    .or_else(|| slot.options.first().cloned())
                    .into_iter()
                    .collect(),
                Action::Choose if slot.id == "resolution_payment" => option(slot, "decline")
                    .or_else(|| forced_value(slot))
                    .into_iter()
                    .collect(),
                _ if slot.id == "mode" => slot
                    .options
                    .iter()
                    .take(usize::from(slot.min))
                    .cloned()
                    .collect(),
                Action::Activate { .. } if slot.id == "price_option" => forced_value(slot)
                    .or_else(|| slot.options.first().cloned())
                    .into_iter()
                    .collect(),
                Action::Choose if self.version != PolicyVersion::V1 && slot.id == "replacement" => {
                    vec![replacement_choice(slot)?]
                }
                _ if self.needs_action_advice() && choices::is_target_slot(&offer.action, slot) => {
                    choices::targets(
                        view,
                        self.seat,
                        offer,
                        slot,
                        self.needs_tactical_advice(),
                        self.needs_extended_continuations(),
                        self.needs_factorized_advice(),
                        self.offer_strategy(view),
                        slot_index,
                        details.as_deref_mut(),
                    )?
                }
                Action::ChooseTriggerTargets { .. }
                    if self.needs_action_advice()
                        && choices::is_grouped_or_modal_target_slot(slot) =>
                {
                    choices::distinct_target_options(slot, usize::from(slot.min), &BTreeSet::new())
                }
                _ if self.needs_action_advice() && choices::is_mana_output(slot) => {
                    choices::mana_output(view, self.seat, slot)
                }
                Action::Choose if self.needs_action_advice() && slot.id == "keep_legend" => {
                    choices::keep_legend(view, self.seat, slot)
                }
                Action::Choose if self.needs_action_advice() && slot.id == "trigger_order" => {
                    choices::trigger_order(slot)?
                }
                Action::Choose if slot.id == "optional_effect" => {
                    vec![choices::optional_effect(view, self.seat, offer, slot)?]
                }
                _ if slot.id.starts_with("cost_") || choices::is_cost_object(slot) => {
                    choices::cost_objects(view, self.seat, slot)?
                }
                Action::Cast { .. } if slot.id.starts_with("target_") => slot
                    .options
                    .iter()
                    .filter_map(|value| self.target_score(view, value).map(|score| (score, value)))
                    .max_by_key(|(score, _)| *score)
                    .map(|(_, value)| value.clone())
                    .into_iter()
                    .collect(),
                Action::Cast { .. } | Action::Activate { .. } if slot.id == "payment" => {
                    if slot.min == 0 {
                        Vec::new()
                    } else {
                        option(slot, "auto").into_iter().collect()
                    }
                }
                Action::Keep | Action::Choose
                    if matches!(slot.id.as_str(), "bottom" | "discard") =>
                {
                    if self.needs_opening_plan()
                        && slot.id == "bottom"
                        && slot.min == 1
                        && let Some(card) = view.opening_plan().as_ref().and_then(|plan| plan.bottom)
                        && let Some(choice) =
                            slot.options.iter().find(|v| choice_object(v) == Some(card))
                    {
                        vec![choice.clone()]
                    } else {
                        lowest_value_options(view, self.seat, slot, usize::from(slot.min))
                    }
                }
                Action::Keep | Action::Choose if slot.id == "order" => slot
                    .options
                    .iter()
                    .take(usize::from(slot.min))
                    .cloned()
                    .collect(),
                _ if slot.min == 0 => Vec::new(),
                _ => forced_value(slot).into_iter().collect(),
            };
            if self.needs_extended_continuations()
                && matches!(
                    offer.action,
                    Action::DeclareAttackers | Action::DeclareBlockers
                )
                && values.len() < usize::from(slot.min)
            {
                continuations::complete_combat_minimum(slot, &mut values);
            }
            if !(usize::from(slot.min)..=usize::from(slot.max)).contains(&values.len()) {
                return None;
            }
            if !values.is_empty() {
                selected.choices.push(ChoiceInput {
                    slot: slot.id.clone(),
                    values,
                });
            }
        }
        Some(selected)
    }

    fn target_score(&self, view: &Observation, value: &ChoiceValue) -> Option<i32> {
        // The admitted player-target spell is burn. The present view has no
        // directional hint for creature-only spells, which cover both buffs
        // and removal. Leave those decisions to the human or fixed input path.
        let seat = choice_player(value)?;
        if seat == self.seat {
            return None;
        }
        view.player(seat).map(|player| player.life.saturating_neg())
    }

    fn battle_protector(&self, view: &Observation, slot: &ChoiceSlot) -> Vec<ChoiceValue> {
        if slot.min != 1 || slot.max != 1 {
            return Vec::new();
        }
        slot.options
            .iter()
            .filter_map(|option| {
                let seat = choice_player(option)?;
                if seat == self.seat {
                    return None;
                }
                Some((opponent_defense_key(view, seat)?, option))
            })
            .min_by_key(|(key, _)| *key)
            .map(|(_, choice)| choice.clone())
            .or_else(|| {
                slot.options
                    .iter()
                    .find(|option| choice_player(option).is_some_and(|seat| seat != self.seat))
                    .cloned()
            })
            .into_iter()
            .collect()
    }

    fn soulbond_partner(&self, view: &Observation, slot: &ChoiceSlot) -> Vec<ChoiceValue> {
        if slot.min != 1 || slot.max != 1 {
            return Vec::new();
        }
        slot.options
            .iter()
            .filter_map(|value| {
                let object = choice_object(value)?;
                let card =
                    battlefield_card(view, object).filter(|card| card.controller == self.seat)?;
                Some(((priority::card_value(card), !card.tapped), value))
            })
            .max_by_key(|(score, _)| *score)
            .map(|(_, choice)| choice.clone())
            .or_else(|| option(slot, "decline"))
            .or_else(|| forced_value(slot))
            .into_iter()
            .collect()
    }

    fn attack(
        &self,
        view: &Observation,
        slot: &ChoiceSlot,
        slot_index: usize,
        details: Option<&mut Vec<DecisionDetail>>,
    ) -> Vec<ChoiceValue> {
        let source = declaration_source(view, self.seat, slot);
        if slot.min == 0 && source.is_some_and(|card| card.power.unwrap_or(0) <= 0) {
            return Vec::new();
        }
        if self.version.level() >= 7
            && let Some(attacker) = source
            && let Some(aim) =
                combat::open_attack(view, self.seat, attacker, slot, slot_index, details)
        {
            return aim;
        }
        // Prefer a thinner public defense. An aggressive baseline attacks with each
        // creature when possible, so mirror matches do not depend on a wall clock.
        let player_aim = slot
            .options
            .iter()
            .filter_map(|option| {
                let seat = choice_player(option)?;
                Some((opponent_defense_key(view, seat)?, option))
            })
            .min_by_key(|(score, _)| *score)
            .map(|(_, choice)| choice.clone());
        if let Some(choice) = player_aim {
            return vec![choice];
        }
        if slot.min == 0 {
            return Vec::new();
        }
        // Mandatory attack whose only legal aims are battles, planeswalkers, or
        // dual-role `aim:<id>:<incarnation>:<role>` options.
        slot.options
            .iter()
            .filter_map(|option| {
                let (object, is_battle) = match option {
                    ChoiceValue::Option { id } => {
                        let (object, kind) = _np_rules_native::game::combat::parse_attack_aim_option_id(id)?;
                        (
                            object,
                            matches!(kind, _np_rules_native::game::combat::AttackedPermanentKind::Battle),
                        )
                    }
                    ChoiceValue::Target {
                        target: Target::Object { object },
                    } => {
                        let is_battle = battlefield_card(view, *object)
                            .is_some_and(|card| card.card_types.contains(&CardType::Battle));
                        (*object, is_battle)
                    }
                    _ => return None,
                };
                let value = battlefield_card(view, object).map_or(0, priority::card_value);
                Some(((i32::from(is_battle), value), option))
            })
            .max_by_key(|(score, _)| *score)
            .map(|(_, choice)| choice.clone())
            .into_iter()
            .collect()
    }

    fn block(
        &self,
        view: &Observation,
        slot: &ChoiceSlot,
        already_blocked: &mut BTreeSet<ObjectRef>,
    ) -> Vec<ChoiceValue> {
        let Some(blocker) = declaration_source(view, self.seat, slot) else {
            return Vec::new();
        };
        let best = slot
            .options
            .iter()
            .filter_map(|option| {
                let object = choice_object(option)?;
                let attacker = battlefield_card(view, object)?;
                if already_blocked.contains(&object) || attacker.keywords.contains(&Keyword::Menace)
                {
                    return None;
                }
                let (power, toughness) = (attacker.power?, attacker.toughness?);
                let (block_power, block_toughness) = (blocker.power?, blocker.toughness?);
                let life = view.player(self.seat)?.life;
                let favorable =
                    block_power >= toughness || block_toughness > power || power >= life;
                favorable.then_some((power, object, option))
            })
            .max_by_key(|(power, _, _)| *power);
        if let Some((_, object, choice)) = best {
            already_blocked.insert(object);
            return vec![choice.clone()];
        }
        Vec::new()
    }
}

fn check_budget(decision: &Decision) -> Result<(), PolicyStop> {
    let mut remaining = MAX_OPTIONS.saturating_sub(decision.offers.len());
    if decision.offers.len() > MAX_OPTIONS {
        return Err(PolicyStop::WorkLimit);
    }
    for offer in &decision.offers {
        remaining = remaining
            .checked_sub(offer.choices.len())
            .ok_or(PolicyStop::WorkLimit)?;
        for slot in &offer.choices {
            remaining = remaining
                .checked_sub(slot.options.len())
                .ok_or(PolicyStop::WorkLimit)?;
        }
    }
    Ok(())
}

fn mix(mut value: u64) -> u64 {
    value = value.wrapping_add(0x9e37_79b9_7f4a_7c15);
    value = (value ^ (value >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
    value = (value ^ (value >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
    value ^ (value >> 31)
}

fn option(slot: &ChoiceSlot, id: &str) -> Option<ChoiceValue> {
    slot.options
        .iter()
        .find(|value| matches!(value, ChoiceValue::Option { id: candidate } if candidate == id))
        .cloned()
}

fn forced_value(slot: &ChoiceSlot) -> Option<ChoiceValue> {
    match slot.options.as_slice() {
        [
            ChoiceValue::NumberRange {
                minimum, maximum, ..
            },
        ] if minimum == maximum => Some(ChoiceValue::Number { value: *minimum }),
        [
            ChoiceValue::WideNumberRange {
                minimum, maximum, ..
            },
        ] if minimum == maximum => Some(ChoiceValue::WideNumber { value: *minimum }),
        [
            ChoiceValue::NumberRange { .. }
            | ChoiceValue::WideNumberRange { .. }
            | ChoiceValue::NonEmptyText,
        ] => None,
        [choice] => Some(choice.clone()),
        _ => None,
    }
}

fn find_slot<'a>(offer: &'a Offer, id: &str) -> Option<&'a ChoiceSlot> {
    offer.choices.iter().find(|slot| slot.id == id)
}

fn has_slot(offer: &Offer, id: &str) -> bool {
    find_slot(offer, id).is_some()
}

// Keep private observation fields at the policy boundary. The combat scorer
// needs only current on-board status and damage, never an authoritative State.
fn combat_status(card: &CardView) -> (bool, u32) {
    (card.phased_out(), card.marked_damage)
}

fn choice_object(value: &ChoiceValue) -> Option<ObjectRef> {
    match value {
        ChoiceValue::Target {
            target: Target::Object { object },
        } => Some(*object),
        _ => None,
    }
}

fn choice_player(value: &ChoiceValue) -> Option<SeatId> {
    match value {
        ChoiceValue::Target {
            target: Target::Player { seat },
        } => Some(*seat),
        _ => None,
    }
}

fn mana_cost_units(cost: _np_rules_native::game::artifacts::ManaCost) -> u32 {
    u32::from(cost.generic) + cost.colored.into_iter().map(u32::from).sum::<u32>()
}

// Only the first full multiplayer opener gets the broader screen. An
// activation or an alternate route must not be inferred from a hidden card.
/// A tactical pilot never ranks floating pure mana ahead of passing. This
/// predicate concerns only its own ranking. It must never remove offers,
/// skip a priority window, or decide whether a mana action is reversible.
pub(super) fn pure_mana(
    definition: &_np_rules_native::game::artifacts::CardDefinition,
    ability: &str,
    offer: &Offer,
) -> bool {
    use _np_rules_native::game::artifacts::{
        AbilityKind, ActivationAccess, ActivationResult, ActivationTiming, CardLayout, ManaOutput,
    };
    use _np_rules_native::game::wire::ManaModeId;
    if definition.layout != CardLayout::Single || definition.token {
        return false;
    }
    let Some(entry) = definition.abilities.iter().find(|a| a.id == ability) else {
        return false;
    };
    let AbilityKind::Activated { activation } = &entry.kind else {
        return false;
    };
    let cost = &activation.cost;
    if !entry.instructions.is_empty()
        || entry.costs.is_some()
        || !entry.targets.is_empty()
        || activation.access != ActivationAccess::BattlefieldController
        || activation.timing != ActivationTiming::Priority
        || !activation.requirements.is_empty()
        || activation.spend_restriction.is_some()
        || !cost.tap_source
        || cost.sacrifice_source
        || cost.exile_source
        || cost.discard_source
        || cost.costs_mana()
        || cost.has_non_mana_payment()
    {
        return false;
    }
    match (&activation.result, offer.choices.as_slice()) {
        (ActivationResult::Mana(ManaOutput::FixedBundle(_) | ManaOutput::OneFrom(_)), []) => true,
        (ActivationResult::Mana(ManaOutput::OneFrom(_)), [slot]) => {
            slot.id == "mana_output"
                && slot.min == 1
                && slot.max == 1
                && !slot.options.is_empty()
                && slot.options.iter().all(|o| {
                    matches!(
                        o,
                        ChoiceValue::ManaOutput {
                            mode: ManaModeId::Color(_)
                        }
                    )
                })
        }
        _ => false,
    }
}

fn opening_assessment(
    version: PolicyVersion,
    seats: usize,
    cards: usize,
    lands: usize,
) -> Assessment {
    if lands == 0 {
        Assessment::fixed(110, "landless_hand")
    } else if version.level() >= 7 && seats >= 3 && cards == 7 && lands == 1 {
        Assessment::fixed(105, "one_land_opener")
    } else if version.level() >= 7 && seats >= 3 && cards == 7 && lands >= 6 {
        Assessment::fixed(105, "flooded_opener")
    } else {
        Assessment::skip("land_available")
    }
}

fn land_count(cards: &[CardView]) -> usize {
    cards
        .iter()
        .filter(|card| card.card_types.contains(&CardType::Land))
        .count()
}

fn untapped_creature_count(cards: &[CardView]) -> usize {
    cards
        .iter()
        .filter(|card| !card.tapped && card.card_types.contains(&CardType::Creature))
        .count()
}

fn opponent_defense_key(view: &Observation, seat: SeatId) -> Option<(usize, i32, SeatId)> {
    let player = view.player(seat)?;
    let defenders = player
        .battlefield
        .iter()
        .filter(|card| !card.tapped && card.power.is_some())
        .count();
    Some((defenders, player.life, seat))
}

fn damage_amount(slot: &ChoiceSlot) -> Option<ChoiceValue> {
    match slot.options.as_slice() {
        [
            ChoiceValue::NumberRange {
                minimum,
                maximum,
                suggested: Some(amount),
            },
        ] if (minimum..=maximum).contains(&amount) => Some(ChoiceValue::Number { value: *amount }),
        _ => None,
    }
}

fn replacement_choice(slot: &ChoiceSlot) -> Option<ChoiceValue> {
    if slot.min != 1 || slot.max != 1 {
        return None;
    }
    if slot.options.len() == 2 && option(slot, "normal").is_some() {
        return option(slot, "command");
    }
    // Damage options are opaque selections in their authority's order. Without
    // effect-direction facts, prefer the first issued alternative.
    let is_damage_choice = slot.options.iter().all(|value| {
        matches!(value, ChoiceValue::Option { id }
            if id.strip_prefix("replacement:").is_some_and(|id| id.parse::<u32>().is_ok()))
    });
    is_damage_choice
        .then(|| slot.options.first().cloned())
        .flatten()
}

fn selection_cards_fallback(
    view: &Observation,
    seat: SeatId,
    slot: &ChoiceSlot,
) -> Vec<ChoiceValue> {
    let min = usize::from(slot.min);
    if min == 0 {
        // Optional `selection_cards` without private advice covers controlled
        // attachment moves (e.g. Ardenn). Leaving attachments in place avoids
        // shifting equipment/auras onto an uninspected recipient.
        return Vec::new();
    }
    let mut ranked: Vec<_> = slot
        .options
        .iter()
        .map(|value| {
            let score = choice_object(value)
                .and_then(|object| view.visible_card(object))
                .map_or(0, |card| {
                    if card.controller == seat {
                        priority::card_value(card)
                    } else {
                        -priority::card_value(card)
                    }
                });
            (score, value)
        })
        .collect();
    ranked.sort_by_key(|(score, _)| std::cmp::Reverse(*score));
    let mut distinct = BTreeSet::new();
    ranked
        .into_iter()
        .filter(|(_, value)| choice_object(value).map_or(true, |object| distinct.insert(object)))
        .take(min)
        .map(|(_, value)| value.clone())
        .collect()
}

fn lowest_value_options(
    view: &Observation,
    seat: SeatId,
    slot: &ChoiceSlot,
    count: usize,
) -> Vec<ChoiceValue> {
    let board_lands = view
        .player(seat)
        .map_or(0, |player| land_count(&player.battlefield));
    let mut ranked: Vec<_> = slot
        .options
        .iter()
        .map(|value| {
            let score = choice_object(value)
                .and_then(|object| view.visible_card(object))
                .map_or(0, |card| {
                    if card.card_types.contains(&CardType::Land) {
                        if board_lands >= 4 { -5 } else { 10 }
                    } else {
                        priority::card_value(card)
                    }
                });
            (score, value)
        })
        .collect();
    ranked.sort_by_key(|(score, _)| *score);
    ranked
        .into_iter()
        .take(count)
        .map(|(_, value)| value.clone())
        .collect()
}

fn battlefield_card(view: &Observation, object: ObjectRef) -> Option<&CardView> {
    view.players
        .iter()
        .flat_map(|player| &player.battlefield)
        .find(|card| card.reference == object)
}

fn declaration_source<'a>(
    view: &'a Observation,
    seat: SeatId,
    slot: &ChoiceSlot,
) -> Option<&'a CardView> {
    view.players
        .iter()
        .find(|player| player.seat == seat)?
        .battlefield
        .iter()
        .find(|card| declaration_slot_id(card.reference) == slot.id)
}

#[cfg(test)]
mod tests {
    use super::*;
    use super::test_support::fixture_catalog;
    use _np_rules_native::game::{
        Game,
        artifacts::{
            AbilityDefinition, AbilityKind, ActivationCost, ActivationResult, ActivationSpec,
            ActivationTiming, CardDefinition, CardProvenance, ManaColor, ManaCost, ManaOutput,
        },
        state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone},
        view::browser,
    };
    use std::sync::Arc;

    #[test]
    fn only_unpriced_tap_mana_can_use_the_pass_shortcut() {
        use _np_rules_native::game::{
            artifacts::{ManaColorDomain, Operation},
            state::ObjectId,
            wire::{ManaModeId, OfferId},
        };
        let mut land = fixture_land(3, "Test land", ManaColor::White);
        land.basic = false;
        let ability = land.abilities[0].id.clone();
        let mut offer = Offer {
            id: OfferId(4),
            action: Action::Activate {
                source: ObjectRef {
                    id: ObjectId(1),
                    incarnation: 0,
                },
                ability: ability.clone(),
            },
            choices: vec![],
        };
        assert!(pure_mana(&land, &ability, &offer));
        assert!(!pure_mana(&land, "unknown", &offer));
        offer.choices.push(ChoiceSlot {
            id: "mana_output".into(),
            min: 1,
            max: 1,
            options: vec![ChoiceValue::ManaOutput {
                mode: ManaModeId::Color(ManaColor::White),
            }],
        });
        assert!(!pure_mana(&land, &ability, &offer));
        let AbilityKind::Activated { activation } = &mut land.abilities[0].kind else {
            unreachable!()
        };
        activation.result =
            ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::CommanderIdentity));
        assert!(pure_mana(&land, &ability, &offer));
        offer.choices[0].min = 0;
        assert!(!pure_mana(&land, &ability, &offer));
        offer.choices[0].min = 1;
        let mut rider = land.clone();
        rider.abilities[0]
            .instructions
            .push(Operation::Draw { amount: 1 });
        assert!(!pure_mana(&rider, &ability, &offer));
        let AbilityKind::Activated { activation } = &mut land.abilities[0].kind else {
            unreachable!()
        };
        activation.cost.life_payment = 1;
        assert!(!pure_mana(&land, &ability, &offer));
    }

    #[test]
    fn passive_pick_requires_a_unique_issued_pass_and_keeps_its_tie_key() {
        use _np_rules_native::game::wire::{DecisionId, DecisionKind, OfferId};
        let actor = SeatId(1);
        let mut pilot = Policy::with_version(actor, 88, PolicyVersion::V8);
        pilot.enable_decision_trace();
        let mut decision = Decision {
            actor,
            revision: 20,
            id: DecisionId(19),
            kind: DecisionKind::Priority,
            offers: vec![
                Offer {
                    id: OfferId(0),
                    action: Action::Concede,
                    choices: vec![],
                },
                Offer {
                    id: OfferId(4),
                    action: Action::Pass,
                    choices: vec![],
                },
            ],
        };
        let original = pilot.tie_state;
        let pick = pilot.pass_if_forced(&decision, 1, |_| false).unwrap();
        assert_eq!(pilot.record(pick).offer_id, OfferId(4));
        let trace = pilot.take_decision_trace().unwrap();
        assert_eq!(trace.chosen_index, 1);
        assert_eq!(trace.offers[0].reason, "no_concession");
        assert_eq!(trace.offers[1].rank, Some(0));
        assert_eq!(trace.offers[1].tie_break, Some(original));
        assert_eq!(pilot.tie_state, mix(original));
        decision.offers.push(Offer {
            id: OfferId(6),
            action: Action::Choose,
            choices: vec![],
        });
        assert!(pilot.pass_if_forced(&decision, 1, |_| true).is_none());
        decision.offers[2].action = Action::Pass;
        assert!(pilot.pass_if_forced(&decision, 1, |_| true).is_none());
        decision.offers.pop();
        decision.actor = SeatId(0);
        assert!(pilot.pass_if_forced(&decision, 1, |_| true).is_none());
        decision.actor = actor;
        decision.kind = DecisionKind::Choice;
        assert!(pilot.pass_if_forced(&decision, 1, |_| true).is_none());
    }

    #[test]
    fn comparison_preserves_memory_without_copying_trace_or_changing_checkpoint() {
        let mut original = Policy::with_version(SeatId(1), 926, PolicyVersion::V7);
        original.mulligans = 1;
        original.activation_turn = 4;
        original.enable_decision_trace();
        let before = serde_json::to_value(original.checkpoint(3)).unwrap();
        let fork = original.fork_for_comparison(PolicyVersion::V8).unwrap();
        assert_eq!(fork.seat(), original.seat());
        assert_eq!(fork.version, PolicyVersion::V8);
        assert!(!fork.trace_enabled);
        assert!(fork.fork_for_comparison(PolicyVersion::V1).is_none());
        let resumed = fork.fork_for_comparison(PolicyVersion::V7).unwrap();
        assert_eq!(serde_json::to_value(resumed.checkpoint(3)).unwrap(), before);
        assert_eq!(
            serde_json::to_value(original.checkpoint(3)).unwrap(),
            before
        );
    }

    #[test]
    fn modern_policies_redraw_extreme_full_multiplayer_openers() {
        for lands in 0..=7 {
            let score =
                |version, seats, cards| opening_assessment(version, seats, cards, lands).value;
            assert_eq!(
                score(PolicyVersion::V7, 4, 7).is_some(),
                !(2..=5).contains(&lands)
            );
            for (ver, n, size) in [
                (PolicyVersion::V6, 4, 7),
                (PolicyVersion::V7, 2, 7),
                (PolicyVersion::V7, 4, 6),
            ] {
                assert_eq!(score(ver, n, size).is_some(), lands == 0);
            }
        }
    }

    #[test]
    fn uses_numeric_recommendation_without_sending_range() {
        let slot = ChoiceSlot {
            id: "damage".to_owned(),
            min: 1,
            max: 1,
            options: vec![ChoiceValue::NumberRange {
                minimum: 0,
                maximum: 5,
                suggested: Some(3),
            }],
        };
        assert_eq!(damage_amount(&slot), Some(ChoiceValue::Number { value: 3 }));
        assert_eq!(forced_value(&slot), None);
    }

    #[test]
    fn replacement_prefers_command_and_keeps_the_issued_damage_order() {
        let mut slot = ChoiceSlot {
            id: "replacement".into(),
            min: 1,
            max: 1,
            options: ["normal", "command"]
                .into_iter()
                .map(|id| ChoiceValue::Option { id: id.into() })
                .collect(),
        };
        assert_eq!(replacement_choice(&slot), Some(slot.options[1].clone()));
        assert_eq!(forced_value(&slot), None);
        slot.options = ["replacement:4", "replacement:1"]
            .into_iter()
            .map(|id| ChoiceValue::Option { id: id.into() })
            .collect();
        assert_eq!(replacement_choice(&slot), Some(slot.options[0].clone()));
        slot.options.push(ChoiceValue::Option {
            id: "unknown".into(),
        });
        assert_eq!(replacement_choice(&slot), None);
    }

    #[test]
    fn changing_unseen_card_ids_and_order_does_not_change_policy() {
        let definitions: Vec<_> = [
            ("Mountain", ManaColor::Red),
            ("Island", ManaColor::Blue),
            ("Forest", ManaColor::Green),
            ("Plains", ManaColor::White),
            ("Swamp", ManaColor::Black),
        ]
        .into_iter()
        .enumerate()
        .map(|(index, (name, color))| fixture_land(index, name, color))
        .collect();
        let seat = SeatId(0);
        let opponent = SeatId(1);
        let cards = definitions
            .iter()
            .zip([
                (seat, Zone::Hand),
                (opponent, Zone::Hand),
                (opponent, Zone::Hand),
                (opponent, Zone::Library),
                (opponent, Zone::Library),
            ])
            .map(|(definition, (owner, zone))| FixtureCard {
                definition: definition.id.clone(),
                owner,
                controller: owner,
                zone,
                tapped: false,
                commander: false,
            })
            .collect();
        let basic = Fixture {
            game_id: "policy-observer-fixture".into(),
            seed: 17,
            first_player: seat,
            config: GameConfig::default(),
            players: ["first", "second"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect(),
            cards,
        };
        let mut permuted = basic.clone();
        // Fixture row order allocates object and physical IDs. Rotate every
        // hidden row while preserving the one publicly addressable offer source.
        permuted.cards[1..].rotate_left(1);
        let catalog = Arc::new(fixture_catalog(definitions).unwrap());
        let first = Game::from_checked_fixture(Arc::clone(&catalog), basic).unwrap();
        let second = Game::from_checked_fixture(catalog, permuted).unwrap();
        let before = first.observe(Viewer::Seat(seat)).unwrap();
        let after = second.observe(Viewer::Seat(seat)).unwrap();
        assert!(before.player(opponent).unwrap().hand.is_empty());
        assert!(after.player(opponent).unwrap().known_library_top.is_empty());
        assert_eq!(
            browser::capture(&before).unwrap(),
            browser::capture(&after).unwrap()
        );
        for version in [PolicyVersion::V1_1, PolicyVersion::V2, PolicyVersion::V7] {
            let selected = Policy::with_version(seat, 17, version)
                .choose(&before)
                .unwrap()
                .unwrap();
            assert_eq!(
                Policy::with_version(seat, 17, version)
                    .choose(&after)
                    .unwrap(),
                Some(selected.clone())
            );
            assert!(
                before
                    .decision
                    .as_ref()
                    .unwrap()
                    .offers
                    .iter()
                    .any(|offer| {
                        offer.id == selected.offer_id
                            && matches!(offer.action, Action::PlayLand { .. })
                    })
            );
        }
        assert_eq!(
            Policy::new(opponent, 17).choose(&before),
            Err(PolicyStop::WrongViewer)
        );
    }

    #[test]
    fn handles_soulbond_selection_cards_entry_payment_modal_cost_discard_and_aim() {
        let seat = SeatId(0);
        let opponent = SeatId(1);
        let plains = fixture_land(0, "Plains", ManaColor::White);
        let forest = fixture_land(1, "Forest", ManaColor::Green);
        let fixture = Fixture {
            game_id: "policy-decision-shapes".into(),
            seed: 23,
            first_player: seat,
            config: GameConfig::default(),
            players: ["first", "second"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 20,
                })
                .collect(),
            cards: vec![
                FixtureCard {
                    definition: plains.id.clone(),
                    owner: seat,
                    controller: seat,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: forest.id.clone(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let catalog = Arc::new(fixture_catalog(vec![plains, forest]).unwrap());
        let game = Game::from_checked_fixture(catalog, fixture).unwrap();
        let mut view = game.observe(Viewer::Seat(seat)).unwrap();
        let template = view.players[0].hand[0].clone();

        let make_card = |id: u64,
                         controller: SeatId,
                         power: i32,
                         toughness: i32,
                         tapped: bool,
                         card_types: Vec<CardType>| {
            let mut card = template.clone();
            card.reference = ObjectRef {
                id: _np_rules_native::game::state::ObjectId(id),
                incarnation: 1,
            };
            card.owner = controller;
            card.controller = controller;
            card.power = Some(power);
            card.toughness = Some(toughness);
            card.tapped = tapped;
            card.card_types = card_types;
            card.keywords = Vec::new();
            card.colors = vec![ManaColor::White];
            card
        };

        let weak = make_card(10, seat, 1, 1, false, vec![CardType::Creature]);
        let strong = make_card(11, seat, 4, 4, false, vec![CardType::Creature]);
        let battle = make_card(12, opponent, 0, 3, false, vec![CardType::Battle]);
        view.players[0].battlefield = vec![weak.clone(), strong.clone()];
        view.players[1].battlefield = vec![battle.clone()];
        view.players[0].hand = vec![weak.clone(), strong.clone()];

        let policy = Policy::with_version(seat, 23, PolicyVersion::V6);

        // Soulbond prefers highest-value friendly creature, then declines if none.
        let soulbond_slot = ChoiceSlot {
            id: "soulbond_partner".into(),
            min: 1,
            max: 1,
            options: vec![
                ChoiceValue::Target {
                    target: Target::Object {
                        object: weak.reference,
                    },
                },
                ChoiceValue::Target {
                    target: Target::Object {
                        object: strong.reference,
                    },
                },
                ChoiceValue::Option {
                    id: "decline".into(),
                },
            ],
        };
        assert_eq!(
            policy.soulbond_partner(&view, &soulbond_slot),
            vec![soulbond_slot.options[1].clone()]
        );
        let decline_only = ChoiceSlot {
            id: "soulbond_partner".into(),
            min: 1,
            max: 1,
            options: vec![ChoiceValue::Option {
                id: "decline".into(),
            }],
        };
        assert_eq!(
            policy.soulbond_partner(&view, &decline_only),
            vec![ChoiceValue::Option {
                id: "decline".into(),
            }]
        );

        // Controlled attachment set (min=0) leaves attachments untouched;
        // mandatory selection_cards (min=1) chooses the highest-value friendly target.
        let optional_attach = ChoiceSlot {
            id: "selection_cards".into(),
            min: 0,
            max: 2,
            options: vec![ChoiceValue::Target {
                target: Target::Object {
                    object: weak.reference,
                },
            }],
        };
        assert!(selection_cards_fallback(&view, seat, &optional_attach).is_empty());
        let mandatory_aura = ChoiceSlot {
            id: "selection_cards".into(),
            min: 1,
            max: 1,
            options: vec![
                ChoiceValue::Target {
                    target: Target::Object {
                        object: weak.reference,
                    },
                },
                ChoiceValue::Target {
                    target: Target::Object {
                        object: strong.reference,
                    },
                },
            ],
        };
        assert_eq!(
            selection_cards_fallback(&view, seat, &mandatory_aura),
            vec![mandatory_aura.options[1].clone()]
        );

        let mut either = Offer {
            id: _np_rules_native::game::wire::OfferId(19),
            action: Action::Choose,
            choices: vec![
                ChoiceSlot {
                    id: "alternative_discard_qualifying".into(), min: 0, max: 1,
                    options: vec![mandatory_aura.options[0].clone()],
                },
                ChoiceSlot {
                    id: "selection_cards".into(), min: 0, max: 2,
                    options: mandatory_aura.options.clone(),
                },
            ],
        };
        let answer = policy.selection(&view, &either, None).unwrap();
        assert_eq!(answer.choices.len(), 1);
        assert_eq!(answer.choices[0].slot, "alternative_discard_qualifying");
        assert_eq!(answer.choices[0].values, either.choices[0].options);
        either.choices[1].options.remove(0);
        assert!(policy.selection(&view, &either, None).is_none());

        // Discard/bottom choose the lowest-value visible card.
        let discard_slot = ChoiceSlot {
            id: "discard".into(),
            min: 1,
            max: 1,
            options: vec![
                ChoiceValue::Target {
                    target: Target::Object {
                        object: strong.reference,
                    },
                },
                ChoiceValue::Target {
                    target: Target::Object {
                        object: weak.reference,
                    },
                },
            ],
        };
        assert_eq!(
            lowest_value_options(&view, seat, &discard_slot, 1),
            vec![discard_slot.options[1].clone()]
        );

        // Mandatory dual-role attack aim selects the battle role instead of stalling.
        let aim_pw = _np_rules_native::game::combat::attack_aim_option_id(
            battle.reference,
            _np_rules_native::game::combat::AttackedPermanentKind::Planeswalker,
        );
        let aim_battle = _np_rules_native::game::combat::attack_aim_option_id(
            battle.reference,
            _np_rules_native::game::combat::AttackedPermanentKind::Battle,
        );
        let attack_slot = ChoiceSlot {
            id: _np_rules_native::game::combat::declaration_slot_id(weak.reference),
            min: 1,
            max: 1,
            options: vec![
                ChoiceValue::Option { id: aim_pw },
                ChoiceValue::Option {
                    id: aim_battle.clone(),
                },
            ],
        };
        assert_eq!(
            policy.attack(&view, &attack_slot, 0, None),
            vec![ChoiceValue::Option { id: aim_battle }]
        );

        // Entry color, entry life, resolution_payment, mode_count > 1, and cost_<k>
        // all resolve deterministically via Policy::selection.
        let v1_1 = Policy::with_version(seat, 23, PolicyVersion::V1_1);
        let choose_offer = |id: u32, slot: ChoiceSlot| Offer {
            id: _np_rules_native::game::wire::OfferId(id),
            action: Action::Choose,
            choices: vec![slot],
        };
        let entry_color_offer = choose_offer(
            1,
            ChoiceSlot {
                id: "entry_color".into(),
                min: 1,
                max: 1,
                options: vec![
                    ChoiceValue::Option { id: "U".into() },
                    ChoiceValue::Option { id: "W".into() },
                ],
            },
        );
        assert_eq!(
            v1_1.selection(&view, &entry_color_offer, None)
                .unwrap()
                .choices[0]
                .values,
            vec![ChoiceValue::Option { id: "W".into() }]
        );
        let entry_life_offer = choose_offer(
            2,
            ChoiceSlot {
                id: "entry_life".into(),
                min: 1,
                max: 1,
                options: vec![
                    ChoiceValue::Option {
                        id: "pay_life".into(),
                    },
                    ChoiceValue::Option {
                        id: "enter_tapped".into(),
                    },
                ],
            },
        );
        assert_eq!(
            v1_1.selection(&view, &entry_life_offer, None)
                .unwrap()
                .choices[0]
                .values,
            vec![ChoiceValue::Option {
                id: "enter_tapped".into(),
            }]
        );
        let payment_offer = choose_offer(
            3,
            ChoiceSlot {
                id: "resolution_payment".into(),
                min: 1,
                max: 1,
                options: vec![
                    ChoiceValue::Option { id: "pay".into() },
                    ChoiceValue::Option {
                        id: "decline".into(),
                    },
                ],
            },
        );
        assert_eq!(
            v1_1.selection(&view, &payment_offer, None).unwrap().choices[0].values,
            vec![ChoiceValue::Option {
                id: "decline".into(),
            }]
        );
        let modal_offer = choose_offer(
            4,
            ChoiceSlot {
                id: "mode".into(),
                min: 2,
                max: 2,
                options: vec![
                    ChoiceValue::Option {
                        id: "mode_0".into(),
                    },
                    ChoiceValue::Option {
                        id: "mode_1".into(),
                    },
                    ChoiceValue::Option {
                        id: "mode_2".into(),
                    },
                ],
            },
        );
        assert_eq!(
            v1_1.selection(&view, &modal_offer, None).unwrap().choices[0]
                .values
                .len(),
            2
        );
        let cost_offer = Offer {
            id: _np_rules_native::game::wire::OfferId(5),
            action: Action::Cast {
                source: strong.reference,
                ability: "escape".into(),
            },
            choices: vec![ChoiceSlot {
                id: "cost_0".into(),
                min: 2,
                max: 2,
                options: vec![
                    ChoiceValue::CostObject {
                        object: strong.reference,
                    },
                    ChoiceValue::CostObject {
                        object: weak.reference,
                    },
                ],
            }],
        };
        assert_eq!(
            v1_1.selection(&view, &cost_offer, None).unwrap().choices[0].values,
            vec![
                ChoiceValue::CostObject {
                    object: weak.reference,
                },
                ChoiceValue::CostObject {
                    object: strong.reference,
                },
            ]
        );
        let effect_mana_offer = choose_offer(
            6,
            ChoiceSlot {
                id: "effect_mana_color".into(),
                min: 1,
                max: 1,
                options: vec![
                    ChoiceValue::Option { id: "U".into() },
                    ChoiceValue::Option { id: "W".into() },
                ],
            },
        );
        assert_eq!(
            v1_1.selection(&view, &effect_mana_offer, None)
                .unwrap()
                .choices[0]
                .values,
            vec![ChoiceValue::Option { id: "W".into() }]
        );
        let price_option_offer = Offer {
            id: _np_rules_native::game::wire::OfferId(7),
            action: Action::Activate {
                source: strong.reference,
                ability: "alt_price".into(),
            },
            choices: vec![ChoiceSlot {
                id: "price_option".into(),
                min: 1,
                max: 1,
                options: vec![
                    ChoiceValue::Option {
                        id: "price_0".into(),
                    },
                    ChoiceValue::Option {
                        id: "price_1".into(),
                    },
                ],
            }],
        };
        assert_eq!(
            v1_1.selection(&view, &price_option_offer, None)
                .unwrap()
                .choices[0]
                .values,
            vec![ChoiceValue::Option {
                id: "price_0".into(),
            }]
        );
        let modal_cast_offer = Offer {
            id: _np_rules_native::game::wire::OfferId(8),
            action: Action::Cast {
                source: strong.reference,
                ability: "modal_spell".into(),
            },
            choices: vec![ChoiceSlot {
                id: "mode".into(),
                min: 2,
                max: 3,
                options: vec![
                    ChoiceValue::Option {
                        id: "mode_0".into(),
                    },
                    ChoiceValue::Option {
                        id: "mode_1".into(),
                    },
                    ChoiceValue::Option {
                        id: "mode_2".into(),
                    },
                ],
            }],
        };
        assert_eq!(
            v1_1.selection(&view, &modal_cast_offer, None)
                .unwrap()
                .choices[0]
                .values
                .len(),
            2
        );
    }

    fn fixture_land(index: usize, name: &str, color: ManaColor) -> CardDefinition {
        let id = format!("50000000-0000-0000-0000-{index:012}");
        let mut output = [0; 6];
        output[color.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.clone(),
            name: name.into(),
            card_types: vec![CardType::Land],
            legendary: false,
            world: false,
            basic: true,
            snow: false,
            token: false,
            subtypes: vec![name.into()],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![color],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: _np_rules_native::game::artifacts::ActivationAccess::BattlefieldController,
                        spend_restriction: None,
                        requirements: Default::default(),
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle(output)),
                    },
                },
                targets: vec![],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
                instructions: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }
}

/// Trusted offline analysis only. Review a single different strategy using
/// the incumbent seat's own memory, with no command, result or opponent
/// hand as input. Never issue this private trace to another participant.
/// The proposal has not been accepted and must not be counted as a move.
pub fn preview_ranker(
    game: &_np_rules_native::game::Game,
    seat: SeatId,
    incumbent: &Policy,
    alternative: PolicyVersion,
) -> Result<Option<(Command, Decision, DecisionTrace)>, PilotError> {
    let mut candidate = incumbent
        .fork_for_comparison(alternative)
        .ok_or(PilotError::Policy(PolicyStop::UnsupportedDecision))?;
    candidate.enable_decision_trace();
    let Some((pick, issued)) = game.propose_pilot(seat, &candidate)? else {
        return Ok(None);
    };
    let command = candidate.record(pick);
    let trace = candidate.take_decision_trace().ok_or_else(|| {
        PilotError::Observation(Error::new(
            ErrorCode::InvalidState,
            "comparison trace is missing",
        ))
    })?;
    Ok(Some((command, issued, trace)))
}

impl _np_rules_native::game::pilot::PilotPolicy for Policy {
    type Proposal = PolicyPick;
    type MemoryUpdate = PolicyUpdate;

    fn seat(&self) -> SeatId {
        self.seat()
    }

    fn advice(&self) -> _np_rules_native::game::pilot::PilotAdvice {
        _np_rules_native::game::pilot::PilotAdvice {
            action: self.needs_action_advice(),
            tactical: self.needs_tactical_advice(),
            pressure: self.needs_pressure_advice(),
            commander: self.needs_commander_advice(),
            equip_commanders: self.equip_commanders(),
            resource: self.needs_resource_advice(),
            opening: self.needs_opening_plan(),
            color: self.needs_color_advice(),
            price_opening_colors: self.price_opening_colors(),
            initiative: self.needs_initiative(),
            adaptive: self.adaptive(),
            continuation: self.needs_continuation_advice(),
            extended_continuations: self.needs_extended_continuations(),
        }
    }

    fn clear_decision_trace(&mut self) {
        self.clear_decision_trace();
    }

    fn ignores_mana_offer(
        &self,
        definition: &_np_rules_native::game::artifacts::CardDefinition,
        ability: &str,
        offer: &Offer,
    ) -> bool {
        pure_mana(definition, ability, offer)
    }

    fn pass_if_forced(
        &self,
        decision: &Decision,
        turn: u64,
        plain_mana: impl Fn(&Offer) -> bool,
    ) -> Option<Self::Proposal> {
        self.pass_if_forced(decision, turn, plain_mana)
    }

    fn propose(
        &self,
        observation: &Observation,
        quote: impl FnMut(&PaymentQuoteRequest) -> Result<PaymentQuote, Error>,
    ) -> Result<Option<Self::Proposal>, PilotError> {
        if self.needs_continuation_advice() {
            self.propose_with_quote(observation, quote)
        } else {
            self.propose(observation).map_err(PilotError::Policy)
        }
    }

    fn into_command(proposal: Self::Proposal) -> (Command, Self::MemoryUpdate) {
        split_pick(proposal)
    }

    fn record(&mut self, update: Self::MemoryUpdate) {
        self.record_update(update);
    }
}
