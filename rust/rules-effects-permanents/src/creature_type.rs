//! Draft for effects/creature_type.rs at 7b441dafa. The scheduler owns command issuance.
//! The effects dispatcher must supply the authenticated public prefix from the event journal.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::creature_type::{Request, Step};

use crate::host::{EffectsPermanentsHost, MatchContext, ReadStage};
use super::invalid_state;
use crate::artifacts::{Catalog, CreatureTypeChoiceEffect, Operation, instruction_path::InstructionPath};
use crate::scheduler::StackEntry;
use crate::state::{SeatId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

const SLOT: &str = "choose_creature_type";

pub use np_card_program::vocabulary::CREATURE_SUBTYPES as TYPES;

fn admitted(id: &str, excluded: Option<&str>) -> bool {
    Some(id) != excluded && TYPES.binary_search(&id).is_ok()
}

fn selection_error() -> Error {
    Error::new(ErrorCode::InvalidSelection, "Expected one offered creature type")
}


pub struct Plan<'a> {
    seats: Vec<SeatId>,
    excluded: Option<&'a str>,
}

fn plan<'a>(
    host: &dyn EffectsPermanentsHost, state: &State, catalog: &'a Catalog, entry: &StackEntry, at: &InstructionPath,
) -> Result<Option<Plan<'a>>, Error> {
    if catalog.schema_version() < 6 || !entry.targets_checked
        || at.root() != entry.instruction || !entry.reflexive_body.is_empty()
    {
        return Err(invalid_state("invalid creature type preflight"));
    }
    let operation = host.operation_at(catalog, entry, at)?;
    operation.validate()?;
    let Operation::ChooseCreatureType { excluded, effect } = operation else {
        return Err(invalid_state("creature type path changed"));
    };
    let excluded = excluded.as_deref();
    if excluded.is_some_and(|id| TYPES.binary_search(&id).is_err()) {
        return Err(invalid_state("unknown excluded creature type"));
    }
    if let Some(slot) = operation.target_slot()
        && host.current_bound_target(state, entry, slot)?.is_none()
    {
        return Ok(None);
    }
    let seats = if matches!(effect, CreatureTypeChoiceEffect::ApnapGraveyardReturn) {
        host.apnap_order(state)
    } else {
        let seat = entry.object.controller;
        if !state.player(seat).map_err(invalid_state)?.in_game { return Ok(None); }
        vec![seat]
    };
    Ok(Some(Plan { seats, excluded }))
}

pub fn controlled_creatures_of_type(
    host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, controller: SeatId, subtype: &str,
) -> Result<u32, Error> {
    let query = crate::artifacts::quantity::QueryQuantity {
        domain: crate::artifacts::quantity::QueryDomain::Battlefield,
        predicate: crate::artifacts::ObjectPredicate {
            zones: vec![crate::state::Zone::Battlefield],
            controller: crate::artifacts::ControllerRelation::ContextController,
            types_all: vec![crate::artifacts::CardType::Creature],
            subtypes_any: vec![subtype.into()],
            ..Default::default()
        },
        reduction: crate::artifacts::quantity::QueryReduction::Count,
    };
    let count = host.read_quantity(state, catalog, &query, MatchContext { controller, source: None }, ReadStage::StablePublic)?
        .ok_or_else(|| invalid_state("chosen-type Treasure lost its creature count"))?;
    u32::try_from(count).map_err(|_| invalid_state("chosen-type Treasure count is out of range"))
}

pub trait RequestExt3: Sized {
    fn begin(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath) -> Result<Option<Self>, Error>;
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn checked<'a>(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &'a Catalog, entry: &StackEntry, published: &[(SeatId, String)]) -> Result<Plan<'a>, Error>;
    fn slot(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, published: &[(SeatId, String)]) -> Result<ChoiceSlot, Error>;
    fn answer(self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, published: &[(SeatId, String)], pilot: SeatId, selection: &Selection) -> Result<Step, Error>;
}

impl RequestExt3 for Request {
    fn begin(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath) -> Result<Option<Self>, Error> {
        let Some(plan) = plan(host, state, catalog, entry, &at)? else { return Ok(None) };
        let Some(&actor) = plan.seats.first() else { return Ok(None) };
        Ok(Some(Self { stack: entry.id, path: at, actor, answered: Vec::new() }))
    }
    fn actor(&self) -> SeatId { self.actor }
    fn path(&self) -> &InstructionPath { &self.path }
    fn checked<'a>(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &'a Catalog, entry: &StackEntry, published: &[(SeatId, String)]) -> Result<Plan<'a>, Error> {
        let plan = plan(host, state, catalog, entry, &self.path)?
            .ok_or_else(|| invalid_state("creature type target or controller departed"))?;
        if self.stack != entry.id || plan.seats.get(self.answered.len()) != Some(&self.actor)
            || self.answered.as_slice() != published
            || !self.answered.iter().zip(&plan.seats).all(|((actor, id), seat)| actor == seat && admitted(id, plan.excluded))
        { return Err(invalid_state("creature type prompt no longer matches public answers")); }
        Ok(plan)
    }
    fn slot(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, published: &[(SeatId, String)]) -> Result<ChoiceSlot, Error> {
        let plan = self.checked(host, state, catalog, entry, published)?;
        Ok(ChoiceSlot {
            id: SLOT.into(), min: 1, max: 1,
            options: TYPES.iter().copied().filter(|id| Some(*id) != plan.excluded).map(|id| ChoiceValue::Option { id: id.into() }).collect(),
        })
    }
    fn answer(mut self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, published: &[(SeatId, String)], pilot: SeatId, selection: &Selection) -> Result<Step, Error> {
        let plan = self.checked(host, state, catalog, entry, published)?;
        if pilot != self.actor { return Err(Error::new(ErrorCode::ForeignPilot, "Wrong creature type chooser")); }
        let [choice] = selection.choices.as_slice() else { return Err(selection_error()) };
        let [ChoiceValue::Option { id }] = choice.values.as_slice() else { return Err(selection_error()); };
        if choice.slot != SLOT || !admitted(id, plan.excluded) { return Err(selection_error()); }
        self.answered.push((pilot, id.clone()));
        if let Some(&next) = plan.seats.get(self.answered.len()) { self.actor = next; return Ok(Step::Next(self)); }
        Ok(Step::Apply(self.answered))
    }
}
