//! Repeated public payments that choose a recipient separately for each age counter.

use super::*;
use crate::game::artifacts::{CardType, instruction::UpkeepUnitCost};
use crate::game::state::{SeatId, StackId};
use crate::game::wire::{ChoiceValue, ErrorCode, Target};
use serde::{Deserialize, Serialize};

const ANSWER: &str = "upkeep_payment";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Request {
    stack: StackId,
    actor: SeatId,
    source: ObjectRef,
    age: u32,
    cost: UpkeepUnitCost,
}

pub(in crate::game::effects) fn begin(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, cost: UpkeepUnitCost,
) -> Result<EffectProgress, Error> {
    let Some(source) = upkeep_source(state, entry)? else { return Ok(completed(false)); };
    let age_allowed = {
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        let facts = read.current(source)?.ok_or_else(|| invalid_state("Upkeep source lacks current facts"))?;
        events::allows_permanent_counter_placement(&read, &facts, CounterKind::Age)?
    };
    if age_allowed {
        super::super::place_counters(state, catalog, entry, source, CounterKind::Age, 1)?;
    }
    let age = state.counter_kind_count(source, CounterKind::Age)?;
    if age == 0 {
        return Ok(completed(true));
    }
    Ok(pending_effect(entry, PendingInstruction::CumulativeUpkeepUnits {
        request: Request { stack: entry.id, actor: entry.object.controller, source, age, cost },
    }))
}

fn unit_slot(index: u32) -> String {
    format!("upkeep_unit_{index}")
}

fn option(id: &str) -> ChoiceValue {
    ChoiceValue::Option { id: id.into() }
}

fn invalid_reply() -> Error {
    Error::new(ErrorCode::InvalidSelection, "Cumulative upkeep requires exactly one legal recipient per age counter")
}

impl Request {
    pub(in crate::game::effects) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(in crate::game::effects) fn validate(
        &self, state: &State, entry: &StackEntry, cost: UpkeepUnitCost,
    ) -> Result<(), Error> {
        if self.stack != entry.id || self.actor != entry.object.controller || self.age == 0
            || self.cost != cost || upkeep_source(state, entry)? != Some(self.source)
            || state.counter_kind_count(self.source, CounterKind::Age)? != self.age
        {
            return Err(invalid_state("Repeated upkeep lost its authored source, age, or price"));
        }
        Ok(())
    }

    fn recipients(&self, state: &State, catalog: &Catalog) -> Result<Vec<ChoiceValue>, Error> {
        let mut choices = Vec::new();
        match self.cost {
            UpkeepUnitCost::PlaceMinusCounterOnSource => {
                let read = crate::game::layers::CharacteristicRead::new(state, catalog);
                if let Some(facts) = read.current(self.source)?
                    && events::allows_permanent_counter_placement(&read, &facts, CounterKind::MinusOneMinusOne)?
                {
                    choices.push(ChoiceValue::CostObject { object: self.source });
                }
            }
            UpkeepUnitCost::PlacePlusCounterOnOpposingCreature => {
                let read = crate::game::layers::CharacteristicRead::new(state, catalog);
                for candidate in state.battlefield().filter(|card| !card.phased_out && card.controller != self.actor) {
                    if let Some(facts) = read.current(candidate.reference())?
                        && facts.has_type(CardType::Creature)
                        && events::allows_permanent_counter_placement(&read, &facts, CounterKind::PlusOnePlusOne)?
                    {
                        choices.push(ChoiceValue::CostObject { object: candidate.reference() });
                    }
                }
            }
            UpkeepUnitCost::OpponentGainsLife => {
                for seat in state.live_seats().filter(|&seat| seat != self.actor) {
                    if !events::is_life_gain_prohibited(state, catalog, seat)? {
                        choices.push(ChoiceValue::Target { target: Target::Player { seat } });
                    }
                }
            }
        }
        Ok(choices)
    }

    pub(in crate::game::effects) fn slots(
        &self, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(state, entry, self.cost)?;
        let recipients = self.recipients(state, catalog)?;
        let mut answers = vec![option("decline")];
        if !recipients.is_empty() {
            answers.push(option("pay"));
        }
        let mut slots = vec![ChoiceSlot { id: ANSWER.into(), min: 1, max: 1, options: answers }];
        if !recipients.is_empty() && self.cost != UpkeepUnitCost::PlaceMinusCounterOnSource {
            slots.extend((0..self.age).map(|index| ChoiceSlot {
                id: unit_slot(index), min: 0, max: 1, options: recipients.clone(),
            }));
        }
        Ok(slots)
    }

    pub(in crate::game::effects) fn resume(
        self, state: &mut State, catalog: &Catalog, entry: &StackEntry,
        path: &InstructionPath, selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        let operation = super::super::path::operation_at(catalog, entry, path)?;
        let Operation::CumulativeUpkeepUnits { cost } = operation else {
            return Err(invalid_state("Repeated upkeep lost its authored cost"));
        };
        self.validate(state, entry, *cost)?;
        let choices = selection.choices.iter().find(|input| input.slot == ANSWER)
            .map(|input| input.values.as_slice());
        if matches!(choices, Some([ChoiceValue::Option { id }]) if id == "decline") {
            if selection.choices.len() != 1 {
                return Err(invalid_reply());
            }
            return super::super::start_zone_change(state, catalog, entry, operation, None, path);
        }
        if !matches!(choices, Some([ChoiceValue::Option { id }]) if id == "pay") {
            return Err(invalid_reply());
        }
        let recipients = self.recipients(state, catalog)?;
        if recipients.is_empty() {
            return Err(invalid_reply());
        }
        let assignments = if *cost == UpkeepUnitCost::PlaceMinusCounterOnSource {
            if selection.choices.len() != 1 {
                return Err(invalid_reply());
            }
            vec![ChoiceValue::CostObject { object: self.source }; self.age as usize]
        } else {
            if selection.choices.len() != self.age as usize + 1 {
                return Err(invalid_reply());
            }
            (0..self.age).map(|index| {
                let slot = unit_slot(index);
                let [choice] = selection.choices.iter().find(|row| row.slot == slot)
                    .map(|row| row.values.as_slice()).ok_or_else(invalid_reply)? else {
                        return Err(invalid_reply());
                    };
                if !recipients.contains(choice) {
                    return Err(invalid_reply());
                }
                Ok(choice.clone())
            }).collect::<Result<Vec<_>, Error>>()?
        };
        let counter = match cost {
            UpkeepUnitCost::PlaceMinusCounterOnSource => Some(CounterKind::MinusOneMinusOne),
            UpkeepUnitCost::PlacePlusCounterOnOpposingCreature => Some(CounterKind::PlusOnePlusOne),
            UpkeepUnitCost::OpponentGainsLife => None,
        };
        if let Some(counter) = counter {
            let legs = assignments.into_iter().map(|choice| {
                let ChoiceValue::CostObject { object } = choice else { return Err(invalid_reply()); };
                Ok(events::ResolvedCounterLeg { object, counter, amount: 1,
                    direction: events::CounterDirection::Place, cause: super::super::cause(entry) })
            }).collect::<Result<Vec<_>, Error>>()?;
            super::super::commit_counter_legs(state, catalog, entry, legs)?;
        } else {
            for choice in assignments {
                let ChoiceValue::Target { target: Target::Player { seat } } = choice else {
                    return Err(invalid_reply());
                };
                events::apply_life_gain(state, catalog, seat, 1, None)?;
            }
        }
        Ok(completed(true))
    }
}
