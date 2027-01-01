//! Actor-scoped encoding and batched policy/value evaluation for simulation tools.
//!
//! Depends only on the native rules library. Call `encode` on the actor's engine
//! observation, then `evaluate_checked`. Keep `choice_domain` on the caller side.
//! Neither authoritative state nor identifiers enter the evaluator. No gameplay,
//! authorization, payment logic, training or device management belongs here.
//! Run `cargo test -p np-ai --locked --offline` for the contract tests.
#![forbid(unsafe_code)]

pub mod policy;

use _np_rules_native::game::{
    Observation,
    artifacts::{CardType, Keyword},
    scheduler::{Direction, Step},
    state::SeatId,
    view::CardView,
    wire::{Action, ChoiceSlot, ChoiceValue, Decision, DecisionKind, Selection, Target, Viewer},
};
use std::collections::{BTreeMap, BTreeSet};

mod coach;
mod evaluation;
pub use coach::{ActorCoach, COACH_VERSION, Explanation, OfferScore, SeatScore, Term, explain};
pub use evaluation::{CpuBaseline, Evaluator, Scores, evaluate_checked};

/// Independent of engine snapshot, catalog and network versions.
pub const OBSERVATION_VERSION: u16 = 2;
pub const ACTION_VERSION: u16 = 2;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    WrongViewer,
    NoDecision,
    InvalidDecision,
    UnknownOffer,
    InvalidPrefix,
    WrongEncoding,
    WrongBatchLength,
    WrongRow,
    WrongShape,
    InvalidScore,
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "actor evaluation: {self:?}")
    }
}

impl std::error::Error for Error {}

/// One player in the relative seating order, including eliminated seats.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SeatFeatures {
    pub active: bool,
    pub priority: bool,
    pub eliminated: bool,
    pub life: i32,
    pub poison: u32,
    pub energy: u32,
    pub mana: [u32; 6],
    pub land_plays_remaining: u32,
    pub hand_count: usize,
    pub library_count: usize,
    pub battlefield_count: usize,
    pub graveyard_count: usize,
    pub board: BoardFeatures,
}

/// Aggregates from public battlefield characteristics only. None of these
/// estimates asserts attack legality, actual damage or the outcome of combat.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct BoardFeatures {
    pub lands: usize,
    pub creatures: usize,
    pub untapped_creatures: usize,
    pub creature_power: u32,
    pub flying_power: u32,
    /// Visible attack power aimed at this player, ignoring blocks and prevention.
    pub incoming_power: u32,
}

impl BoardFeatures {
    fn from_view(view: &Observation) -> Result<Vec<Self>, Error> {
        let mut boards = vec![Self::default(); view.players.len()];
        // Resolve attacker identities locally in one battlefield scan. Do not
        // rescan all permanents for every attacker in a large token combat.
        let recipients: BTreeMap<_, _> = view
            .attacks
            .iter()
            .filter(|attack| attack.permanent.is_none())
            .map(|attack| (attack.attacker, attack.defender))
            .collect();
        for card in view.players.iter().flat_map(|p| &p.battlefield) {
            let board = boards
                .get_mut(usize::from(card.controller.0))
                .ok_or(Error::InvalidDecision)?;
            board.lands += usize::from(card.card_types.contains(&CardType::Land));
            if card.card_types.contains(&CardType::Creature) {
                board.creatures += 1;
                board.untapped_creatures += usize::from(!card.tapped);
                board.creature_power = board.creature_power.saturating_add(power(card));
                if card.keywords.contains(&Keyword::Flying) {
                    board.flying_power = board.flying_power.saturating_add(power(card));
                }
            }
            if let Some(recipient) = recipients.get(&card.reference) {
                let board = boards
                    .get_mut(usize::from(recipient.0))
                    .ok_or(Error::InvalidDecision)?;
                board.incoming_power = board.incoming_power.saturating_add(power(card));
            }
        }
        Ok(boards)
    }
}

fn power(card: &CardView) -> u32 {
    card.power.unwrap_or_default().max(0) as u32
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActionKind {
    Pass,
    Keep,
    Mulligan,
    Concede,
    PlayLand,
    Cast,
    ExileForLater,
    TurnFaceUp,
    UnlockRoom,
    Activate,
    UndoMana,
    DeclareAttackers,
    DeclareBlockers,
    AssignCombatDamage,
    CommanderZone,
    ChooseTriggerTargets,
    Choose,
}

impl From<&Action> for ActionKind {
    fn from(action: &Action) -> Self {
        match action {
            Action::Pass => Self::Pass,
            Action::Keep => Self::Keep,
            Action::Mulligan => Self::Mulligan,
            Action::Concede => Self::Concede,
            Action::PlayLand { .. } => Self::PlayLand,
            Action::Cast { .. } => Self::Cast,
            Action::ExileForLater { .. } => Self::ExileForLater,
            Action::TurnFaceUp { .. } => Self::TurnFaceUp,
            Action::UnlockRoom { .. } => Self::UnlockRoom,
            Action::Activate { .. } => Self::Activate,
            Action::UndoMana { .. } => Self::UndoMana,
            Action::DeclareAttackers => Self::DeclareAttackers,
            Action::DeclareBlockers => Self::DeclareBlockers,
            Action::AssignCombatDamage => Self::AssignCombatDamage,
            Action::CommanderZone { .. } => Self::CommanderZone,
            Action::ChooseTriggerTargets { .. } => Self::ChooseTriggerTargets,
            Action::Choose => Self::Choose,
        }
    }
}

/// Shapes only. Slot names, option IDs, free text and object refs stay local.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OptionShape {
    Player,
    Object,
    Stack,
    CostObject,
    Amount { min: u64, max: u64 },
    Text,
    Option,
    ManaSource,
    ManaOutput,
}

impl From<&ChoiceValue> for OptionShape {
    fn from(value: &ChoiceValue) -> Self {
        match value {
            ChoiceValue::Target { target } => match target {
                Target::Player { .. } => Self::Player,
                Target::Object { .. } => Self::Object,
                Target::Stack { .. } => Self::Stack,
            },
            ChoiceValue::CostObject { .. } => Self::CostObject,
            ChoiceValue::Number { value } => Self::Amount {
                min: (*value).into(),
                max: (*value).into(),
            },
            ChoiceValue::WideNumber { value } => Self::Amount {
                min: *value,
                max: *value,
            },
            ChoiceValue::NumberRange {
                minimum, maximum, ..
            } => Self::Amount {
                min: (*minimum).into(),
                max: (*maximum).into(),
            },
            ChoiceValue::WideNumberRange {
                minimum, maximum, ..
            } => Self::Amount {
                min: *minimum,
                max: *maximum,
            },
            ChoiceValue::NonEmptyText | ChoiceValue::Text { .. } => Self::Text,
            ChoiceValue::Option { .. } => Self::Option,
            ChoiceValue::ManaSource { .. }
            | ChoiceValue::ManaSourceMode { .. }
            | ChoiceValue::PaidManaSource { .. } => Self::ManaSource,
            ChoiceValue::ManaOutput { .. } => Self::ManaOutput,
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SlotFeatures {
    pub min: u16,
    pub max: u16,
    pub options: Vec<OptionShape>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct OfferFeatures {
    pub kind: ActionKind,
    pub slots: Vec<SlotFeatures>,
    /// Characteristics of the visible source of a cast. Alternate faces
    /// and conditional results may differ from this source.
    pub cast_source: Option<CastSource>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CastSource {
    pub creature: bool,
    pub power: u32,
    pub toughness: u32,
    pub haste: bool,
    pub flying: bool,
}

impl From<&CardView> for CastSource {
    fn from(card: &CardView) -> Self {
        Self {
            creature: card.card_types.contains(&CardType::Creature),
            power: power(card),
            toughness: card.toughness.unwrap_or_default().max(0) as u32,
            haste: card.keywords.contains(&Keyword::Haste),
            flying: card.keywords.contains(&Keyword::Flying),
        }
    }
}

/// A compact, intentionally lossy baseline. Only issued offers are encoded,
/// so each row's variable length list serves as its action mask.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Input {
    pub step: Step,
    pub turn: u64,
    pub stack_depth: usize,
    /// Counts only the actor's fully seen hand. An incomplete view remains unknown.
    pub hand_lands: Option<usize>,
    pub opposing_stack: bool,
    pub decision_kind: DecisionKind,
    /// Actor first, then the remaining seats in current turn direction.
    pub seats: Vec<SeatFeatures>,
    /// Same order as the originating immutable observation's offers.
    pub offers: Vec<OfferFeatures>,
}

fn issued(view: &Observation, actor: SeatId) -> Result<&Decision, Error> {
    if view.viewer != Viewer::Seat(actor) {
        return Err(Error::WrongViewer);
    }
    let decision = view.decision.as_ref().ok_or(Error::NoDecision)?;
    if decision.actor != actor
        || decision.revision != view.revision
        || view.result.is_some()
        || decision.offers.is_empty()
        || !(2..=6).contains(&view.players.len())
        || view
            .players
            .iter()
            .enumerate()
            .any(|(index, p)| usize::from(p.seat.0) != index)
        || view.player(actor).is_none_or(|p| p.eliminated)
    {
        return Err(Error::InvalidDecision);
    }
    Ok(decision)
}

pub fn encode(view: &Observation, actor: SeatId) -> Result<Input, Error> {
    let decision = issued(view, actor)?;
    let boards = BoardFeatures::from_view(view)?;
    let mut seats = view
        .players
        .iter()
        .zip(boards)
        .map(|(p, board)| SeatFeatures {
            active: view.turn.active == p.seat,
            priority: view.turn.priority == Some(p.seat),
            eliminated: p.eliminated,
            life: p.life,
            poison: p.poison,
            energy: p.energy,
            mana: p.mana,
            land_plays_remaining: p.land_plays_remaining,
            hand_count: p.hand_count,
            library_count: p.library_count,
            battlefield_count: p.battlefield.len(),
            graveyard_count: p.graveyard.len(),
            board,
        })
        .collect::<Vec<_>>();
    seats.rotate_left(usize::from(actor.0));
    if view.turn.direction == Direction::Reverse {
        seats[1..].reverse();
    }
    let offers = decision
        .offers
        .iter()
        .map(|o| OfferFeatures {
            kind: (&o.action).into(),
            cast_source: match o.action {
                Action::Cast { source, .. } => view
                    .visible_card(source)
                    .filter(|card| !card.face_down)
                    .map(CastSource::from),
                _ => None,
            },
            slots: o
                .choices
                .iter()
                .map(|s| SlotFeatures {
                    min: s.min,
                    max: s.max,
                    options: s.options.iter().map(OptionShape::from).collect(),
                })
                .collect(),
        })
        .collect();
    let player = view.player(actor).ok_or(Error::InvalidDecision)?;
    let hand_lands = (player.hand.len() == player.hand_count).then(|| {
        player
            .hand
            .iter()
            .filter(|c| c.card_types.contains(&CardType::Land))
            .count()
    });
    Ok(Input {
        step: view.turn.step,
        turn: view.turn.number,
        stack_depth: view.stack.len(),
        hand_lands,
        opposing_stack: view.stack.iter().any(|item| item.controller != actor),
        decision_kind: decision.kind,
        seats,
        offers,
    })
}

/// Host-only borrowed slot, including its actor-visible references. Never
/// serialize this to an evaluator. Numeric ranges remain symbolic.
pub struct SlotDomain<'a> {
    slot: &'a ChoiceSlot,
    selected: &'a [ChoiceValue],
}

impl SlotDomain<'_> {
    pub fn slot(&self) -> &ChoiceSlot {
        self.slot
    }

    pub fn required(&self) -> usize {
        usize::from(self.slot.min).saturating_sub(self.selected.len())
    }

    pub fn remaining(&self) -> usize {
        usize::from(self.slot.max) - self.selected.len()
    }

    pub fn accepts(&self, candidate: &ChoiceValue) -> bool {
        self.remaining() > 0 && !self.selected.contains(candidate) && self.slot.accepts(candidate)
    }
}

/// Validate a partial selection against this observation's issued domains.
/// Slot shape alone cannot prove cross-slot legality, affordability or freshness.
/// Requote costs through the game and submit with the original decision/revision.
/// An empty result means no slot capacity remains. All returned slots having
/// required() == 0 means the shape is complete, though optional picks may remain.
pub fn choice_domain<'a>(
    view: &'a Observation,
    actor: SeatId,
    offer_index: usize,
    prefix: &'a Selection,
) -> Result<Vec<SlotDomain<'a>>, Error> {
    let offer = issued(view, actor)?
        .offers
        .get(offer_index)
        .ok_or(Error::UnknownOffer)?;
    let mut seen = BTreeSet::new();
    let mut open = Vec::new();
    let mut matched = 0;
    for slot in &offer.choices {
        if slot.min > slot.max || !seen.insert(&slot.id) {
            return Err(Error::InvalidDecision);
        }
        let selected = match prefix.choices.iter().find(|p| p.slot == slot.id) {
            Some(p) => {
                matched += 1;
                p.values.as_slice()
            }
            None => &[],
        };
        if selected.len() > usize::from(slot.max)
            || selected
                .iter()
                .enumerate()
                .any(|(i, v)| selected[..i].contains(v) || !slot.accepts(v))
        {
            return Err(Error::InvalidPrefix);
        }
        let domain = SlotDomain { slot, selected };
        if domain.remaining() != 0 {
            open.push(domain);
        }
    }
    if matched != prefix.choices.len() {
        return Err(Error::InvalidPrefix);
    }
    Ok(open)
}
