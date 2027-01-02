//! An untargeted upkeep choice that widens to the controller's creatures after completion.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::dungeon::untap::{Request};

use np_card_program::artifacts::{AbilityKind, CardType, TriggerEvent, trigger::PlayerRelation};
use np_rules_state_data::artifacts::Catalog;
use crate::{
    EffectProgress, PendingInstruction, completed, invalid_state, pending_effect,
};
use crate::event_reads as events;
use crate::host::EffectsRulesHost;
use np_rules_state_data::scheduler::{StackEntry, Step};
use np_rules_state_data::state::{ObjectRef, SeatId, State};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

const SLOT: &str = "dungeon_creature_untap";

pub use np_card_program::vocabulary::dungeon::is_opponent_upkeep;


fn completed_dungeon(state: &State, actor: SeatId) -> bool {
    state
        .dungeon_journey(actor)
        .is_some_and(|journey| journey.has_completed_any())
}

fn candidates(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    let mut result = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let object = card.reference();
        if host
            .current_characteristics(state, catalog, object)?
            .is_some_and(|facts| facts.controller == actor && facts.has_type(CardType::Creature))
        {
            result.push(object);
        }
    }
    Ok(result)
}

fn untap(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    objects: &[ObjectRef],
) -> Result<EffectProgress, Error> {
    let events = host.commit_ordinary_taps(
        state,
        catalog,
        objects,
        false,
        np_rules_state_data::events::tap::CommittedTapCause::Effect,
    )?;
    Ok(completed(!events.is_empty()))
}

pub fn resolve(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    let available = candidates(host, state, catalog, actor)?;
    if available.is_empty() {
        return Ok(completed(false));
    }
    if completed_dungeon(state, actor) {
        return untap(host, state, catalog, &available);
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

pub trait RequestExt6: Sized {
    fn actor(&self) -> SeatId;
    fn validate(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn slot(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn resume(
        &self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error>;
}

impl RequestExt6 for Request {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn validate(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if self.actor != entry.object.controller
            || completed_dungeon(state, self.actor)
            || self.candidates.is_empty()
            || self.candidates != candidates(host, state, catalog, self.actor)?
        {
            return Err(invalid_state(
                "Dungeon creature untap changed its choice domain",
            ));
        }
        Ok(())
    }
    fn slot(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, catalog, entry)?;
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
    fn resume(
        &self,
        host: &dyn EffectsRulesHost,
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
        let offer = self.slot(host, state, catalog, entry)?;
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
        untap(host, state, catalog, &[*object])
    }
}
