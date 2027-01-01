//! Airbend moves the declared legal targets together, then grants their owners the fixed exile price.
use std::collections::BTreeSet;

use super::{bindings, effect_error, invalid_state, single_declared_target_group_len};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::instruction::AirbendSubjects;
use crate::game::events::{self, ZoneArrival, ZoneProposal};
use crate::game::scheduler::StackEntry;
use crate::game::state::{State, Zone};
use crate::game::wire::Error;

pub(super) fn proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    subjects: AirbendSubjects,
) -> Result<Vec<ZoneProposal>, Error> {
    let count = match subjects {
        AirbendSubjects::OptionalCreature | AirbendSubjects::OtherControlledNonlands => {
            single_declared_target_group_len(entry)?
                .ok_or_else(|| invalid_state("airbend lost its announced group"))?
        }
        AirbendSubjects::Nonland
        | AirbendSubjects::OtherCreature
        | AirbendSubjects::ControlledCreature => 1,
    };
    let mut selected = BTreeSet::new();
    let mut moves = Vec::new();
    for slot in 0..count {
        let Some(subject) = bindings::legal_target_object(state, catalog, entry, slot)? else {
            continue;
        };
        if !selected.insert(subject) {
            return Err(invalid_state("airbend repeats an announced incarnation"));
        }
        moves.push(
            ZoneProposal::for_object(state, subject, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))?,
        );
    }
    Ok(moves)
}

pub(super) fn publish_permissions(
    state: &mut State,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
) -> Result<(), Error> {
    if crate::game::scheduler::stack(state).last() != Some(entry) {
        return Err(invalid_state(
            "airbend permissions require the resolving stack entry",
        ));
    }
    for arrival in arrivals
        .iter()
        .filter(|arrival| arrival.destination == Zone::Exile)
    {
        if !entry
            .object
            .targets
            .contains(&crate::game::wire::Target::Object {
                object: arrival.previous,
            })
        {
            return Err(invalid_state(
                "airbend permission lost its announced departure",
            ));
        }
        events::publish_airbend_arrival(state, arrival)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}
