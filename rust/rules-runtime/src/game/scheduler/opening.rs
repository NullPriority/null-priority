//! London mulligan authority and the held private bottom-card cohort.

use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

use super::{MulliganBottomTiming, PendingKind, SchedulerEvent, Step, invalid_state, live, turn};
use crate::game::artifacts::{
    AbilityKind, ActivationResult, CardType, Catalog, LibraryInstruction, ManaOutput, Operation,
    private_selection::LibrarySelection,
};
use crate::game::events::{self, EventKind};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error};

pub(super) const BOTTOM: &str = "bottom";

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MulliganStatus {
    Pending,
    Bottoming,
    Kept,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum OpeningDecisionKind {
    Declare,
    Bottom,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
pub struct OpeningDecisionScope {
    pub kind: OpeningDecisionKind,
    pub simultaneous: bool,
    pub round: u32,
    pub penalty: usize,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct BottomReply {
    pub actor: SeatId,
    pub objects: Vec<ObjectRef>,
}

/// Simultaneous redrawers keep their exact choices until everyone answers.
/// A keeper's own bottom request suspends the current declaration.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct BottomCohort {
    pub(super) actors: Vec<SeatId>,
    pub(super) responses: Vec<BottomReply>,
}

impl BottomCohort {
    pub(super) fn next_actor(&self) -> Option<SeatId> {
        self.actors.get(self.responses.len()).copied()
    }

    pub(super) fn validate(&self, state: &State, actor: SeatId) -> Result<(), Error> {
        let opening = &state.scheduler.opening;
        let mode = bottom_timing(state);
        if turn(state).step != Step::Opening
            || opening.number == 0
            || self.next_actor() != Some(actor)
            || self.actors.iter().copied().collect::<BTreeSet<_>>().len() != self.actors.len()
            || mode == MulliganBottomTiming::NativeCombinedKeep
            || mode == MulliganBottomTiming::AtKeep
                && (self.actors != [actor] || opening.remaining.first() != Some(&actor))
            || mode == MulliganBottomTiming::AfterRedraw
                && (!opening.remaining.is_empty() || !opening.redrawing.is_empty())
        {
            return Err(invalid_state(
                "Mulligan bottom cohort differs from the active opening round",
            ));
        }
        let eligible = super::apnap_order(state)
            .into_iter()
            .filter(|seat| self.actors.contains(seat));
        if !eligible.eq(self.actors.iter().copied()) {
            return Err(invalid_state(
                "Mulligan bottom actors differ from the active seat order",
            ));
        }
        for &seat in &self.actors {
            let penalty = mulligan_penalty(state, seat)?;
            if !live(state, seat)
                || state.player(seat)?.kept_hand
                || penalty == 0
                || penalty > state.objects_in(seat, Zone::Hand).len()
                || penalty > state.config().opening_hand_size
            {
                return Err(invalid_state(
                    "Mulligan bottom requires a living eligible seat and its exact penalty",
                ));
            }
        }
        for (reply, &seat) in self.responses.iter().zip(&self.actors) {
            if reply.actor != seat {
                return Err(invalid_state(
                    "Mulligan bottom response differs from its cohort order",
                ));
            }
            validate_objects(state, seat, &reply.objects)?;
        }
        Ok(())
    }
}

pub(super) fn validate_objects(
    state: &State,
    actor: SeatId,
    chosen: &[ObjectRef],
) -> Result<(), Error> {
    if chosen.len() != mulligan_penalty(state, actor)?
        || chosen.iter().copied().collect::<BTreeSet<_>>().len() != chosen.len()
        || chosen.iter().any(|&reference| {
            !state
                .object(reference)
                .is_ok_and(|card| card.owner == actor && card.zone == Zone::Hand)
        })
    {
        return Err(invalid_state(
            "Mulligan bottom requires the exact distinct cards in the acting hand",
        ));
    }
    Ok(())
}

pub(super) fn bottom_timing(state: &State) -> MulliganBottomTiming {
    state
        .rules_profile()
        .scheduler_modes()
        .mulligan_bottom_timing()
}

/// Reconstruct the actual declarations and redraw order before trusting a
/// private continuation. The current hand contents cannot prove this history.
pub(super) fn validate_round_history(state: &State) -> Result<(), Error> {
    let opening = &state.scheduler.opening;
    let roster = state
        .players()
        .iter()
        .map(|player| player.id)
        .collect::<Vec<_>>();
    let first = roster
        .iter()
        .position(|seat| *seat == state.starting_player())
        .ok_or_else(|| invalid_state("Opening history has no actual starting seat"))?;
    let order = roster[first..].iter().chain(&roster[..first]).copied();
    let free = state.config().effective_free_mulligans(roster.len());
    let mut round = 0_u32;
    let mut remaining = VecDeque::new();
    let mut waiting = VecDeque::new();
    let mut intended_bottom = Vec::new();
    let mut kept = BTreeSet::new();
    let mut redraws = BTreeMap::<SeatId, u32>::new();
    let mut entered_turn = false;
    for event in events::journal(state) {
        let EventKind::Scheduler(kind) = &event.kind else {
            continue;
        };
        let accepted = match *kind {
            SchedulerEvent::TurnBegan { .. } => {
                entered_turn = true;
                true
            }
            SchedulerEvent::MulliganRound { round: next } => {
                if entered_turn
                    || round.checked_add(1) != Some(next)
                    || !remaining.is_empty()
                    || !waiting.is_empty()
                {
                    false
                } else {
                    remaining = order.clone().filter(|seat| !kept.contains(seat)).collect();
                    intended_bottom.clear();
                    round = next;
                    !remaining.is_empty()
                }
            }
            SchedulerEvent::Kept { seat, .. } => {
                !entered_turn && remaining.pop_front() == Some(seat) && kept.insert(seat)
            }
            SchedulerEvent::MulliganDeclared {
                seat,
                round: declared,
            } => {
                if entered_turn || declared != round || remaining.pop_front() != Some(seat) {
                    false
                } else {
                    waiting.push_back(seat);
                    true
                }
            }
            SchedulerEvent::MulliganRedrawn { seat, penalty } => {
                if entered_turn || !remaining.is_empty() || waiting.pop_front() != Some(seat) {
                    false
                } else {
                    let taken = redraws.entry(seat).or_default();
                    *taken = taken
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("Saved mulligan count exhausted"))?;
                    if penalty > 0 {
                        intended_bottom.push(seat);
                    }
                    usize::try_from(taken.saturating_sub(free)) == Ok(penalty)
                }
            }
            _ => true,
        };
        if !accepted {
            return Err(invalid_state(
                "Saved opening history changed declaration or redraw order",
            ));
        }
    }
    if opening.number != round
        || !remaining
            .iter()
            .copied()
            .eq(opening.remaining.iter().copied())
        || !waiting
            .iter()
            .copied()
            .eq(opening.redrawing.iter().copied())
        || (entered_turn && round != 0 && kept.len() != roster.len())
        || state.players().iter().any(|player| {
            player.kept_hand != kept.contains(&player.id)
                || player.mulligans_taken != redraws.get(&player.id).copied().unwrap_or(0)
        })
    {
        return Err(invalid_state(
            "Saved opening state differs from its actual mulligans",
        ));
    }
    if bottom_timing(state) == MulliganBottomTiming::AfterRedraw
        && !intended_bottom.is_empty()
        && turn(state).step == Step::Opening
        && opening
            .bottom
            .as_ref()
            .is_none_or(|group| group.actors != intended_bottom)
    {
        return Err(invalid_state(
            "Saved simultaneous bottom omits a paid redrawer",
        ));
    }
    Ok(())
}

pub fn mulligan_round(state: &State) -> u32 {
    state.scheduler.opening.number
}

pub fn mulligan_penalty(state: &State, seat: SeatId) -> Result<usize, Error> {
    let free = state
        .config()
        .effective_free_mulligans(state.players().len());
    usize::try_from(state.player(seat)?.mulligans_taken.saturating_sub(free)).map_err(invalid_state)
}

pub fn mulligan_status(state: &State, seat: SeatId) -> Result<MulliganStatus, Error> {
    if state.player(seat)?.kept_hand {
        return Ok(MulliganStatus::Kept);
    }
    Ok(
        if state
            .scheduler
            .opening
            .bottom
            .as_ref()
            .is_some_and(|group| group.actors.contains(&seat))
        {
            MulliganStatus::Bottoming
        } else {
            MulliganStatus::Pending
        },
    )
}

/// Reports only the opening grant issued to the authorized viewer.
pub fn opening_decision_scope(
    state: &State,
    viewer: SeatId,
) -> Result<Option<OpeningDecisionScope>, Error> {
    let Some(pending) = state
        .scheduler
        .pending
        .as_ref()
        .filter(|pending| pending.actor == viewer)
    else {
        return Ok(None);
    };
    let kind = match &pending.kind {
        PendingKind::Opening => OpeningDecisionKind::Declare,
        PendingKind::OpeningBottom => OpeningDecisionKind::Bottom,
        _ => return Ok(None),
    };
    super::validate_pending_header(state, pending)?;
    Ok(Some(OpeningDecisionScope {
        kind,
        simultaneous: kind == OpeningDecisionKind::Bottom
            && bottom_timing(state) == MulliganBottomTiming::AfterRedraw,
        round: mulligan_round(state),
        penalty: mulligan_penalty(state, viewer)?,
    }))
}

pub(super) fn mulligan_reason_slot(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Option<ChoiceSlot>, Error> {
    if bottom_timing(state) == MulliganBottomTiming::NativeCombinedKeep
        || !state.config().realistic_mulligan_guard
        || state.player(actor)?.mulligans_taken
            < state
                .config()
                .effective_free_mulligans(state.players().len())
        || !functional_opening_hand(catalog, state, actor)?
    {
        return Ok(None);
    }
    Ok(Some(ChoiceSlot {
        id: "override_reason".into(),
        min: 1,
        max: 1,
        options: vec![ChoiceValue::NonEmptyText],
    }))
}

fn functional_opening_hand(catalog: &Catalog, state: &State, actor: SeatId) -> Result<bool, Error> {
    let mut colors = [false; 5];
    for card in state
        .cards()
        .filter(|card| card.owner == actor && card.commander.is_some())
    {
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("Opening commander definition is absent"))?;
        for color in &definition.color_identity {
            if let Some(slot) = colors.get_mut(color.index()) {
                *slot = true;
            }
        }
    }
    let mut lands = 0;
    let mut early_acceleration = false;
    let mut sources = [false; 5];
    for &id in state.objects_in(actor, Zone::Hand) {
        let card = state
            .card(id)
            .ok_or_else(|| invalid_state("Opening hand contains an unknown object"))?;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("Opening card definition is absent"))?;
        if definition.has_type(CardType::Land) {
            lands += 1;
            for ability in &definition.abilities {
                if let AbilityKind::Activated { activation } = &ability.kind
                    && let ActivationResult::Mana(ManaOutput::FixedBundle(bundle)) =
                        &activation.result
                {
                    for (available, amount) in sources.iter_mut().zip(bundle) {
                        *available |= *amount > 0;
                    }
                }
            }
        } else if !early_acceleration
            && definition.mana_cost.as_ref().is_none_or(|cost| {
                u32::from(cost.generic) + cost.colored.iter().copied().map(u32::from).sum::<u32>()
                    <= 2
            })
        {
            early_acceleration = definition
                .abilities
                .iter()
                .any(|ability| match &ability.kind {
                    AbilityKind::Activated { activation } => {
                        matches!(&activation.result, ActivationResult::Mana(_))
                    }
                    AbilityKind::Spell => ability.instructions.iter().any(land_search),
                    _ => false,
                });
        }
    }
    let missing_colors = colors
        .into_iter()
        .zip(sources)
        .any(|(required, available)| required && !available);
    Ok(
        ((2..=5).contains(&lands) || lands == 1 && early_acceleration)
            && !(missing_colors && lands <= 2 && !early_acceleration),
    )
}

fn land_search(operation: &Operation) -> bool {
    matches!(
        operation,
        Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand { .. }
                | LibraryInstruction::SearchTargetControllerBasic { .. }
                | LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLand { .. }
                },
        }
    )
}
