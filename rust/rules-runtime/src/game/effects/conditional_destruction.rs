//! Resolution-only creature predicates for destructive effects.

use super::{bindings, cause};
use crate::game::artifacts::instruction::CreatureDestructionCondition;
use crate::game::artifacts::recipient::RegenerationPolicy;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{self, DestructionCause, DestructionProposal};
use crate::game::scheduler::StackEntry;
use crate::game::state::{State, Zone};
use crate::game::wire::Error;

pub(super) fn proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
    condition: CreatureDestructionCondition,
) -> Result<Vec<DestructionProposal>, Error> {
    let Some(subject) = bindings::legal_bound_object(state, catalog, entry, usize::from(target))?
    else {
        return Ok(Vec::new());
    };
    let Some(facts) = crate::game::layers::current_characteristics(state, catalog, subject)? else {
        return Ok(Vec::new());
    };
    if facts.zone != Zone::Battlefield || !facts.has_type(CardType::Creature) {
        return Ok(Vec::new());
    }
    let eligible = match condition {
        CreatureDestructionCondition::Tapped => state.object(subject)?.tapped,
        CreatureDestructionCondition::ManaValueWithBattlefieldDeparture {
            maximum,
            raised_maximum,
        } => {
            let maximum = if events::controller_had_battlefield_departure_this_turn(
                state,
                entry.object.controller,
            ) {
                raised_maximum
            } else {
                maximum
            };
            facts
                .mana_value
                .is_some_and(|value| value <= u32::from(maximum))
        }
    };
    Ok(eligible
        .then(|| DestructionProposal {
            subject,
            cause: DestructionCause::Effect {
                event: cause(entry),
            },
            regeneration: RegenerationPolicy::Allowed,
        })
        .into_iter()
        .collect())
}
