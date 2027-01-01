//! Deterministic headless decisions over the same seat-limited view as a client.

mod announcement_choices;
mod checkpoint;
mod choices;
mod continuations;
mod interaction;
mod library;
mod paid_intent;
mod priority;

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;
use std::fmt;

pub use checkpoint::{ExpectedPolicy, IncompatiblePolicy, PolicyCheckpoint};

use super::actions::PaymentQuote;
use super::artifacts::{CardType, Keyword};
use super::combat::declaration_slot_id;
use super::state::{ObjectRef, SeatId};
use super::view::{CardView, Observation};
use super::wire::{
    Action, ChoiceInput, ChoiceSlot, ChoiceValue, Command, Decision, Error, Offer,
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
        }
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
        ]
        .into_iter()
        .find(|version| version.id() == id)
    }

    pub fn tracks_decision_counts(self) -> bool {
        matches!(self, Self::V4 | Self::V5 | Self::V6)
    }
}

#[derive(Debug, Eq, PartialEq)]
pub enum PolicyStop {
    WrongViewer,
    WorkLimit,
    UnsupportedDecision,
    UnsupportedGrant(Vec<String>),
}

impl fmt::Display for PolicyStop {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::WrongViewer => "policy requires the routed pilot's own observation",
            Self::WorkLimit => "policy work limit exceeded by this decision",
            Self::UnsupportedDecision => "policy could not fill an offered decision",
            Self::UnsupportedGrant(slots) => {
                return write!(
                    formatter,
                    "policy could not fill issued slots {}",
                    slots.join(", ")
                );
            }
        })
    }
}

#[derive(Debug, Eq, PartialEq)]
pub enum PilotError {
    Authority(Error),
    Observation(Error),
    Policy(PolicyStop),
}

impl fmt::Display for PilotError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Authority(error) | Self::Observation(error) => error.fmt(formatter),
            Self::Policy(error) => error.fmt(formatter),
        }
    }
}

impl std::error::Error for PilotError {}

impl From<PolicyStop> for PilotError {
    fn from(error: PolicyStop) -> Self {
        Self::Policy(error)
    }
}

pub(crate) struct PolicyPick {
    pub(crate) command: Command,
    mulligan: bool,
    activation: Option<(u64, ActivationUse)>,
    decision_counts: Option<DecisionCounts>,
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
            tie_state: mix(game_seed ^ u64::from(seat.0) ^ 0xa6d1_399e_78d3_b4c7),
            mulligans: 0,
            activation_turn: 0,
            activations: Vec::new(),
            decision_counts: version
                .tracks_decision_counts()
                .then(|| Box::new(DecisionCounts::default())),
        }
    }

    pub fn seat(&self) -> SeatId {
        self.seat
    }

    pub fn needs_action_advice(&self) -> bool {
        matches!(
            self.version,
            PolicyVersion::V2
                | PolicyVersion::V3
                | PolicyVersion::V4
                | PolicyVersion::V5
                | PolicyVersion::V6
        )
    }

    pub fn needs_tactical_advice(&self) -> bool {
        matches!(
            self.version,
            PolicyVersion::V3 | PolicyVersion::V4 | PolicyVersion::V5 | PolicyVersion::V6
        )
    }

    pub fn needs_continuation_advice(&self) -> bool {
        self.version.tracks_decision_counts()
    }

    pub fn needs_extended_continuations(&self) -> bool {
        matches!(self.version, PolicyVersion::V5 | PolicyVersion::V6)
    }

    pub fn needs_factorized_advice(&self) -> bool {
        self.version == PolicyVersion::V6
    }

    pub fn decision_counts(&self) -> Option<DecisionCounts> {
        self.decision_counts.as_deref().copied()
    }

    pub fn choose(&mut self, view: &Observation) -> Result<Option<Command>, PolicyStop> {
        Ok(self.propose(view)?.map(|pick| self.record(pick)))
    }

    pub(crate) fn propose(&self, view: &Observation) -> Result<Option<PolicyPick>, PolicyStop> {
        self.pick(view, |_, offer| {
            if self.needs_extended_continuations() {
                if continuations::resolution_payment(offer) || paid_intent::nonprinted_route(offer)
                {
                    return Ok(None);
                }
                if let Some(selection) =
                    continuations::selection(view, self.seat, offer, self.needs_factorized_advice())
                {
                    return Ok(selection);
                }
            }
            if self.needs_continuation_advice() {
                if let Some(library_choice) = library::selection(view, self.seat, offer) {
                    return Ok(library_choice);
                }
                if paid_intent::requires_quote(offer) {
                    return Ok(None);
                }
            }
            Ok(self.selection(view, offer))
        })
    }

    pub(crate) fn propose_with_quote(
        &self,
        view: &Observation,
        mut quote: impl FnMut(&PaymentQuoteRequest) -> Result<PaymentQuote, Error>,
    ) -> Result<Option<PolicyPick>, PilotError> {
        let mut budget = paid_intent::QuoteBudget::default();
        let mut pick = self.pick(view, |decision, offer| {
            if self.needs_extended_continuations() {
                if continuations::resolution_payment(offer) {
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
                    return Ok(selection);
                }
            }
            if let Some(library_choice) = library::selection(view, self.seat, offer) {
                return Ok(library_choice);
            }
            if paid_intent::requires_quote(offer)
                || self.needs_extended_continuations() && paid_intent::nonprinted_route(offer)
                || self.needs_factorized_advice() && paid_intent::requires_factorized_quote(offer)
            {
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
            Ok(self.selection(view, offer))
        })?;
        if let Some(counts) = pick.as_mut().and_then(|pick| pick.decision_counts.as_mut()) {
            counts.quote_calls = budget.calls();
        }
        Ok(pick)
    }

    fn pick<E: From<PolicyStop>>(
        &self,
        view: &Observation,
        mut select: impl FnMut(&Decision, &Offer) -> Result<Option<Selection>, E>,
    ) -> Result<Option<PolicyPick>, E> {
        #[cfg(feature = "native-profile")]
        let _profile = crate::game::profile::scope("policy.choose");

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
        let mut offers: Vec<_> = decision
            .offers
            .iter()
            .filter_map(|offer| {
                let score = self.score(view, offer)?;
                Some((score, self.public_tie(view, &offer.action), offer))
            })
            .collect();
        let decision_counts = self.needs_continuation_advice().then(|| DecisionCounts {
            issued_offers: decision.offers.len(),
            strategically_ranked_offers: offers.len(),
            quote_calls: 0,
        });
        offers.sort_by_key(|(score, tie, _)| std::cmp::Reverse((*score, *tie)));
        for (_, _, offer) in offers {
            if let Some(selection) = select(decision, offer)? {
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
        self.tie_state = mix(self.tie_state);
        if pick.mulligan {
            self.mulligans = self.mulligans.saturating_add(1);
        }
        if let Some((turn, activation)) = pick.activation {
            if self.activation_turn != turn {
                self.activation_turn = turn;
                self.activations.clear();
            }
            self.activations.push(activation);
        }
        if let Some((totals, selection)) = self.decision_counts.as_mut().zip(pick.decision_counts) {
            totals.add(selection);
        }
        pick.command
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

    fn score(&self, view: &Observation, offer: &Offer) -> Option<i32> {
        match offer.action {
            Action::Keep => Some(100),
            Action::Mulligan => {
                let me = view.player(self.seat)?;
                let lands = land_count(&me.hand);
                // Keep a known playable hand. Never infer a hidden hand from counts.
                (self.mulligans == 0 && !me.hand.is_empty() && lands == 0).then_some(110)
            }
            Action::PlayLand { .. } => Some(90),
            Action::Cast { .. } if self.needs_extended_continuations() => {
                priority::extended_cast_score(
                    view,
                    self.seat,
                    offer,
                    self.needs_factorized_advice(),
                )
            }
            Action::Cast { .. } if self.needs_continuation_advice() => {
                priority::contextual_cast_score(view, self.seat, offer)
            }
            Action::Cast { .. } if self.needs_action_advice() => {
                priority::cast_score(view, self.seat, offer, self.needs_tactical_advice())
            }
            Action::Cast { .. } => Some(if view.stack.is_empty() { 70 } else { -10 }),
            Action::DeclareAttackers | Action::DeclareBlockers | Action::AssignCombatDamage => {
                Some(100)
            }
            Action::CommanderZone { .. } | Action::Choose => Some(100),
            Action::ChooseTriggerTargets { .. } if self.needs_action_advice() => Some(100),
            Action::Pass => Some(0),
            Action::Activate {
                source,
                ref ability,
            } if self.needs_action_advice() => {
                let used = if view.turn.number == self.activation_turn {
                    self.activations.as_slice()
                } else {
                    &[]
                };
                if used.len() >= MAX_OPTIONAL_ACTIVATIONS_PER_TURN
                    || used
                        .iter()
                        .any(|row| row.source == source && row.ability == *ability)
                {
                    return None;
                }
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
                    })
            }
            // Price formation already accounts for ordinary mana sources. The
            // baseline does not float mana, choose arbitrary activations, or concede.
            Action::Activate { .. }
            | Action::TurnFaceUp { .. }
            | Action::ExileForLater { .. }
            | Action::UndoMana { .. }
            | Action::UnlockRoom { .. }
            | Action::Concede
            | Action::ChooseTriggerTargets { .. } => None,
        }
    }

    fn selection(&self, view: &Observation, offer: &Offer) -> Option<Selection> {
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
        for slot in &offer.choices {
            let mut values = match offer.action {
                Action::DeclareAttackers => self.attack(view, slot),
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
                    lowest_value_options(view, self.seat, slot, usize::from(slot.min))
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
                let card = battlefield_card(view, object)
                    .filter(|card| card.controller == self.seat)?;
                Some(((priority::card_value(card), !card.tapped), value))
            })
            .max_by_key(|(score, _)| *score)
            .map(|(_, choice)| choice.clone())
            .or_else(|| option(slot, "decline"))
            .or_else(|| forced_value(slot))
            .into_iter()
            .collect()
    }

    fn attack(&self, view: &Observation, slot: &ChoiceSlot) -> Vec<ChoiceValue> {
        let source = declaration_source(view, self.seat, slot);
        if slot.min == 0 && source.is_some_and(|card| card.power.unwrap_or(0) <= 0) {
            return Vec::new();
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
                        let (object, kind) = super::combat::parse_attack_aim_option_id(id)?;
                        (
                            object,
                            matches!(kind, super::combat::AttackedPermanentKind::Battle),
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

fn mana_cost_units(cost: super::artifacts::ManaCost) -> u32 {
    u32::from(cost.generic) + cost.colored.into_iter().map(u32::from).sum::<u32>()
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

fn selection_cards_fallback(view: &Observation, seat: SeatId, slot: &ChoiceSlot) -> Vec<ChoiceValue> {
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
        .filter(|(_, value)| {
            choice_object(value).map_or(true, |object| distinct.insert(object))
        })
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
    use crate::game::{
        Game,
        artifacts::{
            AbilityDefinition, AbilityKind, ActivationCost, ActivationResult, ActivationSpec,
            ActivationTiming, CardDefinition, CardProvenance, ManaColor, ManaCost, ManaOutput,
            fixture_catalog,
        },
        state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone},
        view::browser,
    };
    use std::sync::Arc;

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
        for version in [PolicyVersion::V1_1, PolicyVersion::V2] {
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

        let make_card = |id: u64, controller: SeatId, power: i32, toughness: i32, tapped: bool, card_types: Vec<CardType>| {
            let mut card = template.clone();
            card.reference = ObjectRef {
                id: crate::game::state::ObjectId(id),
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
            id: super::super::wire::OfferId(19),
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
        let answer = policy.selection(&view, &either).unwrap();
        assert_eq!(answer.choices.len(), 1);
        assert_eq!(answer.choices[0].slot, "alternative_discard_qualifying");
        assert_eq!(answer.choices[0].values, either.choices[0].options);
        either.choices[1].options.remove(0);
        assert!(policy.selection(&view, &either).is_none());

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
        let aim_pw = super::super::combat::attack_aim_option_id(
            battle.reference,
            super::super::combat::AttackedPermanentKind::Planeswalker,
        );
        let aim_battle = super::super::combat::attack_aim_option_id(
            battle.reference,
            super::super::combat::AttackedPermanentKind::Battle,
        );
        let attack_slot = ChoiceSlot {
            id: super::super::combat::declaration_slot_id(weak.reference),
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
            policy.attack(&view, &attack_slot),
            vec![ChoiceValue::Option { id: aim_battle }]
        );

        // Entry color, entry life, resolution_payment, mode_count > 1, and cost_<k>
        // all resolve deterministically via Policy::selection.
        let v1_1 = Policy::with_version(seat, 23, PolicyVersion::V1_1);
        let choose_offer = |id: u32, slot: ChoiceSlot| Offer {
            id: super::super::wire::OfferId(id),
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
            v1_1.selection(&view, &entry_color_offer)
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
            v1_1.selection(&view, &entry_life_offer)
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
            v1_1.selection(&view, &payment_offer)
                .unwrap()
                .choices[0]
                .values,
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
            v1_1.selection(&view, &modal_offer).unwrap().choices[0]
                .values
                .len(),
            2
        );
        let cost_offer = Offer {
            id: super::super::wire::OfferId(5),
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
            v1_1.selection(&view, &cost_offer).unwrap().choices[0].values,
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
            v1_1.selection(&view, &effect_mana_offer)
                .unwrap()
                .choices[0]
                .values,
            vec![ChoiceValue::Option { id: "W".into() }]
        );
        let price_option_offer = Offer {
            id: super::super::wire::OfferId(7),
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
            v1_1.selection(&view, &price_option_offer)
                .unwrap()
                .choices[0]
                .values,
            vec![ChoiceValue::Option {
                id: "price_0".into(),
            }]
        );
        let modal_cast_offer = Offer {
            id: super::super::wire::OfferId(8),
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
            v1_1.selection(&view, &modal_cast_offer)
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
                        access: super::super::artifacts::ActivationAccess::BattlefieldController,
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
