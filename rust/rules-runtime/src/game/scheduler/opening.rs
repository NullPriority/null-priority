//! London mulligan authority and the held private bottom-card cohort.

use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

use super::{MulliganBottomTiming, PendingKind, SchedulerEvent, Step, invalid_state, live, turn};
use crate::game::artifacts::{
    AbilityKind, ActivationResult, CardType, Catalog, LibraryInstruction, ManaOutput, Operation,
    private_selection::LibrarySelection,
};
use crate::game::effects::static_permissions::{
    StaticActionPermission, StaticPermissionSource, is_opening_hand_battlefield_eligible,
    visible_opening_hand_candidates_for_viewer,
};
use crate::game::events::{self, EventKind};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, Viewer};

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
        super::turn::validate_apnap_subset(
            state,
            &self.actors,
            true,
            "Mulligan bottom actors differ from the active seat order",
        )?;
        for &seat in &self.actors {
            let penalty = mulligan_penalty(state, seat)?;
            if state.player(seat)?.kept_hand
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

fn is_card_in_actor_hand(state: &State, actor: SeatId, reference: ObjectRef) -> bool {
    state
        .object(reference)
        .is_ok_and(|card| card.owner == actor && card.zone == Zone::Hand)
}

pub(super) fn validate_objects(
    state: &State,
    actor: SeatId,
    chosen: &[ObjectRef],
) -> Result<(), Error> {
    if chosen.len() != mulligan_penalty(state, actor)?
        || chosen.iter().copied().collect::<BTreeSet<_>>().len() != chosen.len()
        || chosen
            .iter()
            .any(|&reference| !is_card_in_actor_hand(state, actor, reference))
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
            SchedulerEvent::OpeningHandExileRedraw { seat, round: declared, .. } => {
                !entered_turn && declared == round && remaining.front() == Some(&seat)
                    && usize::try_from(redraws.get(&seat).copied().unwrap_or(0).saturating_sub(free))
                        .is_ok_and(|penalty| penalty < state.config().opening_hand_size)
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
                | LibraryInstruction::SearchTargetControllerLandWithBasicType { .. }
                | LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLand { .. }
                },
        }
    )
}

/// Pregame opening-hand action kinds (CR 103.6) such as Leylines, Chancellors,
/// and Gemstone Caverns.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum OpeningHandActionKind {
    /// Begins the game on the battlefield (e.g. Leyline cycle).
    BeginOnBattlefield,
    /// Revealed from the opening hand for a pregame trigger (e.g. Chancellor cycle).
    RevealForTrigger,
    /// Begins the game on the battlefield by exiling another card from hand (e.g. Gemstone Caverns).
    BeginOnBattlefieldWithExile,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OpeningHandAction {
    pub card: ObjectRef,
    pub kind: OpeningHandActionKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub exile_card: Option<ObjectRef>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OpeningHandReply {
    pub actor: SeatId,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub actions: Vec<OpeningHandAction>,
}

/// Ordered cohort for pregame opening-hand actions (CR 103.6). Collected in
/// APNAP order starting with the starting player after every living seat has
/// kept its opening hand and before turn 1 begins. Replies are validated
/// against the pre-execution opening hand; once actions execute, cards move
/// out of hand.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OpeningHandCohort {
    pub(super) actors: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(super) responses: Vec<OpeningHandReply>,
}

impl OpeningHandCohort {
    pub(crate) fn next_actor(&self) -> Option<SeatId> {
        self.actors.get(self.responses.len()).copied()
    }

    pub(crate) fn is_complete(&self) -> bool {
        self.responses.len() == self.actors.len()
    }

    pub(crate) fn validate(&self, state: &State, expected_actor: Option<SeatId>) -> Result<(), Error> {
        ensure_pregame_opening_hand_window(state)?;
        super::turn::validate_apnap_subset(
            state,
            &self.actors,
            true,
            "Opening hand action cohort differs from live APNAP order",
        )?;
        if self.responses.len() > self.actors.len() {
            return Err(invalid_state(
                "Opening hand cohort contains extra responses",
            ));
        }
        if let Some(actor) = expected_actor
            && self.next_actor() != Some(actor)
        {
            return Err(invalid_state(
                "Opening hand cohort actor differs from the pending seat",
            ));
        }
        for (reply, &seat) in self.responses.iter().zip(&self.actors) {
            if reply.actor != seat {
                return Err(invalid_state(
                    "Opening hand response differs from its cohort order",
                ));
            }
            validate_opening_hand_reply(state, seat, reply)?;
        }
        Ok(())
    }

    pub(crate) fn record_reply(
        &mut self,
        state: &State,
        reply: OpeningHandReply,
    ) -> Result<bool, Error> {
        ensure_pregame_opening_hand_window(state)?;
        if self.next_actor() != Some(reply.actor) {
            return Err(invalid_state(
                "Opening hand response arrived out of cohort order",
            ));
        }
        validate_opening_hand_reply(state, reply.actor, &reply)?;
        self.responses.push(reply);
        Ok(self.is_complete())
    }
}

/// Prepares an APNAP-ordered `OpeningHandCohort` once all living seats have
/// completed London mulligans and kept their opening hands.
pub(crate) fn prepare_opening_hand_cohort(
    state: &State,
    eligible_actors: &[SeatId],
) -> Result<OpeningHandCohort, Error> {
    ensure_pregame_opening_hand_window(state)?;
    let actors = super::turn::order_apnap_subset(
        state,
        eligible_actors,
        true,
        "Opening hand cohort repeats an eligible seat",
        "Opening hand cohort includes a non-live seat",
    )?;
    Ok(OpeningHandCohort {
        actors,
        responses: Vec::new(),
    })
}

pub(crate) fn validate_opening_hand_reply(
    state: &State,
    actor: SeatId,
    reply: &OpeningHandReply,
) -> Result<(), Error> {
    if reply.actor != actor || !live(state, actor) || !state.player(actor)?.kept_hand {
        return Err(invalid_state(
            "Opening hand action requires the acting living seat with a kept hand",
        ));
    }
    let mut used = BTreeSet::new();
    for action in &reply.actions {
        if !used.insert(action.card) || !is_card_in_actor_hand(state, actor, action.card) {
            return Err(invalid_state(
                "Opening hand action must reference a distinct card in the acting hand",
            ));
        }
        match action.kind {
            OpeningHandActionKind::BeginOnBattlefield
            | OpeningHandActionKind::RevealForTrigger => {
                if action.exile_card.is_some() {
                    return Err(invalid_state(
                        "Opening hand action unexpectedly supplied an exile card",
                    ));
                }
            }
            OpeningHandActionKind::BeginOnBattlefieldWithExile => {
                let exiled = action.exile_card.ok_or_else(|| {
                    invalid_state("Opening hand exile entry requires a second card from hand")
                })?;
                if exiled == action.card
                    || !used.insert(exiled)
                    || !is_card_in_actor_hand(state, actor, exiled)
                {
                    return Err(invalid_state(
                        "Opening hand exile card must be a distinct card in the acting hand",
                    ));
                }
            }
        }
    }
    Ok(())
}

/// Derives `OpeningHandBattlefield` permission sources from `seat`'s current
/// physical, face-up, phased-in opening hand cards when `seat` has not yet
/// begun any turn. Callers must keep these records private to `seat` until
/// reveal.
pub(crate) fn opening_hand_battlefield_sources_for_seat(
    catalog: &Catalog,
    state: &State,
    seat: SeatId,
) -> Result<Vec<StaticPermissionSource>, Error> {
    let player = state.player(seat)?;
    if !player.in_game || !player.kept_hand || player.turns_begun != 0 {
        return Ok(Vec::new());
    }
    let mut sources = Vec::new();
    for &id in state.objects_in(seat, Zone::Hand) {
        let card = state
            .card(id)
            .ok_or_else(|| invalid_state("Opening hand contains an unknown object"))?;
        if card.owner != seat || card.physical.is_none() || card.face_down || card.phased_out {
            continue;
        }
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("Opening card definition is absent"))?;
        for &permission in definition.static_action_permissions() {
            if matches!(
                permission,
                StaticActionPermission::OpeningHandBattlefield {
                    requires_complete_card_program: true,
                }
            ) {
                sources.push(StaticPermissionSource {
                    source: card.reference(),
                    controller: seat,
                    permission,
                });
            }
        }
    }
    Ok(sources)
}

/// Hidden-info-safe pregame query for opening-hand battlefield candidates
/// (e.g. the Leyline cycle under CR 103.6). Only `Viewer::Seat(seat)` may see
/// its eligible cards before reveal, and only during the post-mulligan
/// pregame opening-hand window (`turns_begun == 0`, `kept_hand`).
pub(crate) fn opening_hand_battlefield_candidates_for_viewer(
    state: &State,
    viewer: Viewer,
    seat: SeatId,
    sources: &[StaticPermissionSource],
) -> Vec<ObjectRef> {
    if ensure_pregame_opening_hand_window(state).is_err()
        || !state
            .player(seat)
            .is_ok_and(|player| player.in_game && player.kept_hand && player.turns_begun == 0)
    {
        return Vec::new();
    }
    visible_opening_hand_candidates_for_viewer(state, viewer, seat, sources)
}

/// Validates an opening-hand reply against both hand-membership invariants and
/// the `OpeningHandBattlefield` permission contract (`turns_begun == 0`,
/// `Zone::Hand`, physical, face-up, phased-in).
pub(crate) fn validate_opening_hand_reply_with_permissions(
    state: &State,
    actor: SeatId,
    reply: &OpeningHandReply,
    sources: &[StaticPermissionSource],
) -> Result<(), Error> {
    validate_opening_hand_reply(state, actor, reply)?;
    for action in &reply.actions {
        if action.kind == OpeningHandActionKind::BeginOnBattlefield
            && !is_opening_hand_battlefield_eligible(state, actor, action.card, sources)
        {
            return Err(invalid_state(
                "Opening hand battlefield action requires an eligible OpeningHandBattlefield card",
            ));
        }
    }
    Ok(())
}

fn ensure_pregame_opening_hand_window(state: &State) -> Result<(), Error> {
    let opening = &state.scheduler.opening;
    if turn(state).step != Step::Opening
        || opening.number == 0
        || !opening.remaining.is_empty()
        || !opening.redrawing.is_empty()
        || opening.bottom.is_some()
        || !super::stack(state).is_empty()
    {
        return Err(invalid_state(
            "Opening hand actions are only legal after mulligans conclude in the opening step",
        ));
    }
    if state
        .players()
        .iter()
        .any(|player| player.in_game && !player.kept_hand)
    {
        return Err(invalid_state(
            "Opening hand actions require all living seats to keep their hands first",
        ));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn opening_hand_cohort_serde_omits_empty_responses_and_rejects_unknown_fields() {
        let cohort = OpeningHandCohort {
            actors: vec![SeatId(0), SeatId(1)],
            responses: Vec::new(),
        };
        let value = serde_json::to_value(&cohort).unwrap();
        assert!(value.get("responses").is_none());
        assert_eq!(
            serde_json::from_value::<OpeningHandCohort>(value).unwrap(),
            cohort
        );
        assert!(serde_json::from_str::<OpeningHandCohort>("{}").is_err());
        assert!(
            serde_json::from_value::<OpeningHandCohort>(serde_json::json!({
                "actors": [0],
                "extra": true
            }))
            .is_err()
        );
    }
}
