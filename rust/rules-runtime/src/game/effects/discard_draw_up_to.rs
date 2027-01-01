//! Interactive controller subset discard-and-draw for `Operation::DiscardDrawUpTo`
//! (CR 701.8, CR 121).
//!
//! At resolution the resolving controller chooses `0..=effective_max` distinct
//! cards from their own hand (where `effective_max` is `candidates.len()` for
//! variable-subset schema v3, or `min(maximum, candidates.len())` for
//! fixed-subset schema v2). Chosen cards are discarded simultaneously to
//! `Zone::Graveyard` via `events::prepare_zone_with_options` /
//! `events::commit_zone_change` with `discard_actor = actor`, publishing
//! `events::publish_effect_discard` when arrivals are non-empty, and then the
//! controller draws `chosen.len() + draw_offset` cards via
//! `events::prepare_draw_one` / `events::commit_draw_one`.
//!
//! Choosing 0 cards (or having an empty hand) performs no discard and draws
//! only `draw_offset` cards (0 or 1). Duplicate, out-of-scope, over-max, or
//! non-hand selections and foreign pilots fail closed with zero mutation.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{EffectProgress, PendingInstruction, cause, completed, effect_error, invalid_state, pending_effect};
use crate::game::{
    artifacts::Catalog,
    events::{self, DrawMode, DrawProgress, DrawResult, ZoneOptions, ZoneProgress, ZoneProposal},
    scheduler::StackEntry,
    state::{ObjectRef, SeatId, State, Zone},
    wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target},
};

pub(super) const DISCARD_DRAW_UP_TO_SLOT: &str = "discard_draw_up_to";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct DiscardDrawUpToChoice {
    actor: SeatId,
    /// `None` means `hand_size` (schema v3 variable subset).
    /// `Some(n)` with `n >= 1` means fixed bound (schema v2).
    maximum: Option<u32>,
    /// Extra cards drawn after discarding (`0` or `1`).
    draw_offset: u8,
    /// Canonical sorted snapshot of the actor's hand at resolution.
    candidates: Vec<ObjectRef>,
}

impl DiscardDrawUpToChoice {
    pub(super) fn prepare(
        state: &State,
        entry: &StackEntry,
        maximum: Option<u32>,
        draw_offset: u8,
    ) -> Result<Option<Self>, Error> {
        if matches!(maximum, Some(0)) {
            return Err(invalid_state(
                "discard_draw_up_to fixed maximum must be positive",
            ));
        }
        if draw_offset > 1 {
            return Err(invalid_state(
                "discard_draw_up_to draw_offset must be 0 or 1",
            ));
        }
        let actor = entry.object.controller;
        if !state.player(actor).is_ok_and(|player| player.in_game) {
            return Err(invalid_state(
                "discard_draw_up_to controller is no longer in the game",
            ));
        }
        let candidates = hand_candidates(state, entry, actor)?;
        if candidates.is_empty() {
            return Ok(None);
        }
        Ok(Some(Self {
            actor,
            maximum,
            draw_offset,
            candidates,
        }))
    }

    pub(super) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(super) fn effective_max(&self) -> usize {
        match self.maximum {
            Some(bound) => (bound as usize).min(self.candidates.len()),
            None => self.candidates.len(),
        }
    }

    pub(super) fn validate(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if matches!(self.maximum, Some(0)) {
            return Err(invalid_state(
                "discard_draw_up_to fixed maximum must be positive",
            ));
        }
        if self.draw_offset > 1 {
            return Err(invalid_state(
                "discard_draw_up_to draw_offset must be 0 or 1",
            ));
        }
        if entry.object.controller != self.actor
            || !state.player(self.actor).is_ok_and(|player| player.in_game)
        {
            return Err(invalid_state(
                "discard_draw_up_to lost its original controller",
            ));
        }
        let current = hand_candidates(state, entry, self.actor)?;
        if current != self.candidates {
            return Err(invalid_state(
                "discard_draw_up_to offer differs from current hand",
            ));
        }
        Ok(())
    }

    pub(super) fn slot(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, entry)?;
        let cap = self.effective_max();
        let maximum = u16::try_from(cap)
            .map_err(|_| invalid_state("discard_draw_up_to choice exceeds its reply bound"))?;
        let options = self
            .candidates
            .iter()
            .copied()
            .map(|object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect();
        Ok(ChoiceSlot {
            id: DISCARD_DRAW_UP_TO_SLOT.to_owned(),
            min: 0,
            max: maximum,
            options,
        })
    }

    pub(super) fn resolve(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "only the resolving controller may choose cards to discard",
            ));
        }
        self.validate(state, entry)?;
        let selected = self.decode_selection(selection, actor)?;

        // Re-verify live hand membership before committing any mutation.
        for &object in &selected {
            let card = state.object(object)?;
            if card.zone != Zone::Hand || card.owner != self.actor {
                return Err(invalid_state(
                    "chosen card is no longer in the resolving controller's hand",
                ));
            }
        }

        if !selected.is_empty() {
            discard_batch(state, catalog, entry, self.actor, &selected)?;
        }
        let draw_count = selected.len().saturating_add(usize::from(self.draw_offset));
        if draw_count > 0 {
            draw_cards(state, catalog, entry, self.actor, draw_count)?;
        }
        Ok(completed(!selected.is_empty() || draw_count > 0))
    }

    fn decode_selection(
        &self,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<Vec<ObjectRef>, Error> {
        let invalid = |msg: &'static str| Error::new(ErrorCode::InvalidSelection, msg);
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "only the resolving controller may choose cards to discard",
            ));
        }
        let values = match selection.choices.as_slice() {
            [] => return Ok(Vec::new()),
            [choice] if choice.slot == DISCARD_DRAW_UP_TO_SLOT => choice.values.as_slice(),
            _ => {
                return Err(invalid(
                    "expected a single discard_draw_up_to choice slot",
                ));
            }
        };
        if values.len() > self.effective_max() {
            return Err(invalid(
                "cannot choose more cards to discard than the effect maximum",
            ));
        }

        let mut chosen = BTreeSet::new();
        for value in values {
            match value {
                ChoiceValue::Target {
                    target: Target::Object { object },
                } => {
                    if self.candidates.binary_search(object).is_err() {
                        return Err(invalid(
                            "chosen object is not in the resolving controller's offered hand",
                        ));
                    }
                    if !chosen.insert(*object) {
                        return Err(invalid("duplicate card selected for discard_draw_up_to"));
                    }
                }
                _ => {
                    return Err(invalid(
                        "discard_draw_up_to selection accepts only hand card object targets",
                    ));
                }
            }
        }
        Ok(chosen.into_iter().collect())
    }
}

pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    maximum: Option<u32>,
    draw_offset: u8,
) -> Result<EffectProgress, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "discard_draw_up_to has not passed resolution preflight",
        ));
    }
    match DiscardDrawUpToChoice::prepare(state, entry, maximum, draw_offset)? {
        None => {
            if draw_offset > 0 {
                let actor = entry.object.controller;
                draw_cards(state, catalog, entry, actor, usize::from(draw_offset))?;
                Ok(completed(true))
            } else {
                Ok(completed(false))
            }
        }
        Some(request) => Ok(pending_effect(
            entry,
            PendingInstruction::DiscardDrawUpTo { request },
        )),
    }
}

fn hand_candidates(
    state: &State,
    entry: &StackEntry,
    actor: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    let mut cards = state
        .hand_objects(actor)
        .map_err(|error| effect_error(entry, error))?;
    cards.sort_unstable();
    Ok(cards)
}

fn discard_batch(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    cards: &[ObjectRef],
) -> Result<(), Error> {
    let op_cause = cause(entry);
    let mut proposals = Vec::with_capacity(cards.len());
    for &card in cards {
        let proposal = ZoneProposal::for_object(state, card, Zone::Graveyard, None)
            .map_err(|error| effect_error(entry, error))?;
        if proposal.origin != Zone::Hand || proposal.owner != actor {
            return Err(invalid_state(
                "discard_draw_up_to discard must originate in the controller's hand",
            ));
        }
        let proposal = proposal
            .with_discard_actor(actor)
            .map_err(|error| effect_error(entry, error))?;
        proposals.push(proposal);
    }
    let draft = match events::prepare_zone_with_options(
        state,
        catalog,
        proposals,
        ZoneOptions {
            cause: op_cause,
            ..ZoneOptions::default()
        },
    )
    .map_err(|error| effect_error(entry, error))?
    {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(_) => {
            return Err(invalid_state(
                "discard_draw_up_to discard requires a pending replacement choice",
            ));
        }
    };
    let arrivals = events::commit_zone_change(state, catalog, draft)
        .map_err(|error| effect_error(entry, error))?;
    if !arrivals.is_empty() {
        events::publish_effect_discard(state, catalog, actor, actor, &arrivals, op_cause)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

fn draw_cards(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    count: usize,
) -> Result<(), Error> {
    let op_cause = cause(entry);
    for _ in 0..count {
        let draft = match events::prepare_draw_one(state, catalog, actor, op_cause)
            .map_err(|error| effect_error(entry, error))?
        {
            DrawProgress::Prohibited | DrawProgress::Empty => break,
            DrawProgress::Zone(ZoneProgress::Complete(draft)) => draft,
            DrawProgress::Zone(ZoneProgress::Awaiting(_)) => {
                return Err(invalid_state(
                    "discard_draw_up_to draw requires a pending replacement choice",
                ));
            }
        };
        let _result: DrawResult =
            events::commit_draw_one(state, catalog, actor, DrawMode::DuringPlay, Some(draft))
                .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;
    use crate::game::wire::{ChoiceInput, ErrorCode, Selection};

    fn test_selection(cards: &[ObjectRef]) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: DISCARD_DRAW_UP_TO_SLOT.to_owned(),
                values: cards
                    .iter()
                    .copied()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            }],
        }
    }

    #[test]
    fn decode_selection_allows_empty_and_rejects_invalid() {
        let o1 = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let o2 = ObjectRef {
            id: ObjectId(2),
            incarnation: 1,
        };
        let o3 = ObjectRef {
            id: ObjectId(3),
            incarnation: 1,
        };
        let req = DiscardDrawUpToChoice {
            actor: SeatId(0),
            maximum: Some(2),
            draw_offset: 0,
            candidates: vec![o1, o2, o3],
        };

        // Empty selection (both [] and empty values vec) is allowed.
        assert_eq!(
            req.decode_selection(&Selection { choices: vec![] }, SeatId(0))
                .unwrap(),
            Vec::<ObjectRef>::new()
        );
        assert_eq!(
            req.decode_selection(&test_selection(&[]), SeatId(0))
                .unwrap(),
            Vec::<ObjectRef>::new()
        );

        // Up to maximum distinct candidates accepted.
        assert_eq!(
            req.decode_selection(&test_selection(&[o3, o1]), SeatId(0))
                .unwrap(),
            vec![o1, o3]
        );

        // Over maximum rejected.
        assert_eq!(
            req.decode_selection(&test_selection(&[o1, o2, o3]), SeatId(0))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );

        // Duplicate rejected.
        assert_eq!(
            req.decode_selection(&test_selection(&[o1, o1]), SeatId(0))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );

        // Out-of-scope card rejected.
        let foreign = ObjectRef {
            id: ObjectId(99),
            incarnation: 1,
        };
        assert_eq!(
            req.decode_selection(&test_selection(&[foreign]), SeatId(0))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );

        // Foreign pilot rejected.
        assert_eq!(
            req.decode_selection(&test_selection(&[o1]), SeatId(1))
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
    }

    #[test]
    fn variable_subset_effective_max_uses_hand_size() {
        let o1 = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let o2 = ObjectRef {
            id: ObjectId(2),
            incarnation: 1,
        };
        let o3 = ObjectRef {
            id: ObjectId(3),
            incarnation: 1,
        };
        let req = DiscardDrawUpToChoice {
            actor: SeatId(0),
            maximum: None,
            draw_offset: 1,
            candidates: vec![o1, o2, o3],
        };
        assert_eq!(req.effective_max(), 3);
        assert_eq!(
            req.decode_selection(&test_selection(&[o1, o2, o3]), SeatId(0))
                .unwrap(),
            vec![o1, o2, o3]
        );
    }
}
