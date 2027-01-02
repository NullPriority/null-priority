//! Interactive controller subset discard-and-draw for `Operation::DiscardDrawUpTo`
//! (CR 701.8, CR 121).

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::discard_draw_up_to::DiscardDrawUpToChoice;

use std::collections::BTreeSet;

use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::{ZoneOptions, ZoneProposal};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

use crate::compat::{completed, effect_error, invalid_state, pending_effect};
use crate::host::{
    DrawMode, DrawProgress, DrawResult, EffectProgress, EffectsLibraryHost, ZoneProgress,
};

pub const DISCARD_DRAW_UP_TO_SLOT: &str = "discard_draw_up_to";

pub trait DiscardDrawUpToChoiceExt: Sized {
    fn prepare(
        state: &State,
        entry: &StackEntry,
        maximum: Option<u32>,
        draw_offset: u8,
    ) -> Result<Option<Self>, Error>;
    fn actor(&self) -> SeatId;
    fn effective_max(&self) -> usize;
    fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error>;
    fn slot(&self, state: &State, entry: &StackEntry) -> Result<ChoiceSlot, Error>;
    fn resolve(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error>;
    fn decode_selection(
        &self,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<Vec<ObjectRef>, Error>;
}

impl DiscardDrawUpToChoiceExt for DiscardDrawUpToChoice {
    fn prepare(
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
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn effective_max(&self) -> usize {
        match self.maximum {
            Some(bound) => (bound as usize).min(self.candidates.len()),
            None => self.candidates.len(),
        }
    }
    fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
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
    fn slot(&self, state: &State, entry: &StackEntry) -> Result<ChoiceSlot, Error> {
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
    fn resolve(
        &self,
        host: &dyn EffectsLibraryHost,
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

        for &object in &selected {
            let card = state
                .object(object)
                .map_err(|error| effect_error(entry, error))?;
            if card.zone != Zone::Hand || card.owner != self.actor {
                return Err(invalid_state(
                    "chosen card is no longer in the resolving controller's hand",
                ));
            }
        }

        if !selected.is_empty() {
            discard_batch(host, state, catalog, entry, self.actor, &selected)?;
        }
        let draw_count = selected.len().saturating_add(usize::from(self.draw_offset));
        if draw_count > 0 {
            draw_cards(host, state, catalog, entry, self.actor, draw_count)?;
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

pub fn execute(
    host: &dyn EffectsLibraryHost,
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
                draw_cards(host, state, catalog, entry, actor, usize::from(draw_offset))?;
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
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    cards: &[ObjectRef],
) -> Result<(), Error> {
    let op_cause = host.effect_cause(entry);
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
    let draft = match host
        .prepare_zone_with_options(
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
    let arrivals = host
        .commit_zone_change(state, catalog, draft)
        .map_err(|error| effect_error(entry, error))?;
    if !arrivals.is_empty() {
        host.publish_effect_discard(state, catalog, actor, actor, &arrivals, op_cause)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

fn draw_cards(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    count: usize,
) -> Result<(), Error> {
    let op_cause = host.effect_cause(entry);
    for _ in 0..count {
        let draft = match host
            .prepare_draw_one(state, catalog, actor, op_cause)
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
        let _result: DrawResult = host
            .commit_draw_one(state, catalog, actor, DrawMode::DuringPlay, Some(draft))
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)]
    use crate::ext_prelude::*;
    use super::*;
    use np_rules_state_data::state::ObjectId;
    use np_rules_state_data::wire::{ChoiceInput, ErrorCode, Selection};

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

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
    }

    #[test]
    fn decode_selection_enforces_max_uniqueness_and_actor() {
        let c1 = obj(1);
        let c2 = obj(2);
        let c3 = obj(3);
        let choice = DiscardDrawUpToChoice {
            actor: SeatId(0),
            maximum: Some(2),
            draw_offset: 0,
            candidates: vec![c1, c2, c3],
        };
        assert_eq!(choice.effective_max(), 2);
        assert_eq!(
            choice
                .decode_selection(&Selection { choices: vec![] }, SeatId(0))
                .unwrap(),
            vec![]
        );
        assert_eq!(
            choice
                .decode_selection(&test_selection(&[c3, c1]), SeatId(0))
                .unwrap(),
            vec![c1, c3]
        );
        assert_eq!(
            choice
                .decode_selection(&test_selection(&[c1]), SeatId(1))
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            choice
                .decode_selection(&test_selection(&[c1, c2, c3]), SeatId(0))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            choice
                .decode_selection(&test_selection(&[c1, c1]), SeatId(0))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            choice
                .decode_selection(&test_selection(&[obj(9)]), SeatId(0))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
    }

    #[test]
    fn variable_subset_caps_at_hand_size() {
        let c1 = obj(1);
        let c2 = obj(2);
        let choice = DiscardDrawUpToChoice {
            actor: SeatId(0),
            maximum: None,
            draw_offset: 1,
            candidates: vec![c1, c2],
        };
        assert_eq!(choice.effective_max(), 2);
        assert_eq!(
            choice
                .decode_selection(&test_selection(&[c1, c2]), SeatId(0))
                .unwrap(),
            vec![c1, c2]
        );
    }
}
