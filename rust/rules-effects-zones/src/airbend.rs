//! Airbend moves the declared legal targets together, then grants their owners the fixed exile price.
#[allow(unused_imports)]
use crate::ext_prelude::*;

use std::collections::BTreeSet;

use crate::compat::{effect_error, invalid_state};
use crate::host::EffectsZonesHost;
use np_card_program::artifacts::instruction::AirbendSubjects;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::zone::{ZoneArrival, ZoneProposal};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{State, Zone};
use np_rules_state_data::wire::Error;

pub fn proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    subjects: AirbendSubjects,
) -> Result<Vec<ZoneProposal>, Error> {
    let count = match subjects {
        AirbendSubjects::OptionalCreature | AirbendSubjects::OtherControlledNonlands => host
            .single_declared_target_group_len(entry)?
            .ok_or_else(|| invalid_state("airbend lost its announced group"))?,
        AirbendSubjects::Nonland
        | AirbendSubjects::OtherCreature
        | AirbendSubjects::ControlledCreature => 1,
    };
    let mut selected = BTreeSet::new();
    let mut moves = Vec::new();
    for slot in 0..count {
        let Some(subject) = host.bindings_legal_target_object(state, catalog, entry, slot)? else {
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

pub fn publish_permissions(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
) -> Result<(), Error> {
    if host.stack(state).last() != Some(entry) {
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
            .contains(&np_rules_state_data::wire::Target::Object {
                object: arrival.previous,
            })
        {
            return Err(invalid_state(
                "airbend permission lost its announced departure",
            ));
        }
        host.publish_airbend_arrival(state, arrival)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}
