//! An untargeted upkeep choice that widens to the controller's creatures after completion.
use crate::game::artifacts::{
    AbilityKind, CardType, Catalog, TriggerEvent, trigger::PlayerRelation,
};
use crate::game::effects::{
    EffectProgress, PendingInstruction, completed, invalid_state, pending_effect,
};
use crate::game::events::{self, Cardinality, SourceRoster, StepPlayer, Timing};
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::{StackEntry, Step};
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

const SLOT: &str = "dungeon_creature_untap";

pub(crate) fn is_opponent_upkeep(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
    if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
        && sub.intervening.is_none() && sub.limit.is_none()
        && matches!(sub.timing, Timing::Step {
            step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Opponent),
            only_first_postcombat_main: false,
        }))
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Request {
    actor: SeatId,
    candidates: Vec<ObjectRef>,
}

fn completed_dungeon(state: &State, actor: SeatId) -> bool {
    state
        .dungeon_journey(actor)
        .is_some_and(|journey| journey.has_completed_any())
}

fn candidates(state: &State, catalog: &Catalog, actor: SeatId) -> Result<Vec<ObjectRef>, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    let mut result = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let object = card.reference();
        if frame
            .current(object)?
            .is_some_and(|facts| facts.controller == actor && facts.has_type(CardType::Creature))
        {
            result.push(object);
        }
    }
    Ok(result)
}

fn untap(
    state: &mut State,
    catalog: &Catalog,
    objects: &[ObjectRef],
) -> Result<EffectProgress, Error> {
    let events = events::commit_ordinary_taps(
        state,
        catalog,
        objects,
        false,
        events::CommittedTapCause::Effect,
    )?;
    Ok(completed(!events.is_empty()))
}

pub(crate) fn resolve(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    let available = candidates(state, catalog, actor)?;
    if available.is_empty() {
        return Ok(completed(false));
    }
    if completed_dungeon(state, actor) {
        return untap(state, catalog, &available);
    }
    Ok(pending_effect(
        entry,
        PendingInstruction::DungeonCreatureUntap {
            request: Request {
                actor,
                candidates: available,
            },
        },
    ))
}

impl Request {
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if self.actor != entry.object.controller
            || completed_dungeon(state, self.actor)
            || self.candidates.is_empty()
            || self.candidates != candidates(state, catalog, self.actor)?
        {
            return Err(invalid_state(
                "Dungeon creature untap changed its choice domain",
            ));
        }
        Ok(())
    }

    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        Ok(ChoiceSlot {
            id: SLOT.into(),
            min: 1,
            max: 1,
            options: self
                .candidates
                .iter()
                .map(|&object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }

    pub(crate) fn resume(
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
                "Wrong dungeon untap controller",
            ));
        }
        let offer = self.slot(state, catalog, entry)?;
        let invalid = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "Choose one controlled creature",
            )
        };
        let [choice] = selection.choices.as_slice() else {
            return Err(invalid());
        };
        let [
            value @ ChoiceValue::Target {
                target: Target::Object { object },
            },
        ] = choice.values.as_slice()
        else {
            return Err(invalid());
        };
        if choice.slot != SLOT || !offer.options.contains(value) {
            return Err(invalid());
        }
        untap(state, catalog, &[*object])
    }
}
