//! Resolution-only creature predicates for destructive effects.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use crate::compat::cause;
use crate::host::EffectsZonesHost;
use np_card_program::artifacts::instruction::CreatureDestructionCondition;
use np_card_program::artifacts::recipient::RegenerationPolicy;
use np_card_program::artifacts::CardType;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::destruction_regeneration::{
    DestructionCause, DestructionProposal,
};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{State, Zone};
use np_rules_state_data::wire::Error;

pub fn proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
    condition: CreatureDestructionCondition,
) -> Result<Vec<DestructionProposal>, Error> {
    let Some(subject) =
        host.bindings_legal_target_object(state, catalog, entry, usize::from(target))?
    else {
        return Ok(Vec::new());
    };
    let Some(facts) = host.current_characteristics(state, catalog, subject)? else {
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
            let maximum =
                if host.controller_had_battlefield_departure_this_turn(state, entry.object.controller)
                {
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
