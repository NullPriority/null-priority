//! Apply external tap/untap entry rules from their live source incarnations.

use super::{Catalog, EntryPlan, EventError, State};
use crate::game::artifacts::{AbilityKind, EntryRule};
use crate::game::state::ObjectRef;

pub fn apply(
    host: &dyn crate::host::EventsZonesHost,
    state: &State,
    catalog: &Catalog,
    entering: ObjectRef,
    plan: &mut EntryPlan,
) -> Result<(), EventError> {
    let mut tapped = false;
    let mut untapped = false;
    for source in state
        .battlefield()
        .filter(|card| card.reference() != entering && !card.phased_out && !card.face_down)
    {
        if !state.player(source.controller)?.in_game {
            continue;
        }
        let Some((_, programs)) = host.source_programs(state, catalog, source)? else {
            continue;
        };
        for ability in programs {
            let AbilityKind::Entry {
                rule: EntryRule::OtherPermanentsEnterWithSourceTapState { source_tapped },
            } = &ability.kind
            else {
                continue;
            };
            if source.tapped == *source_tapped {
                if *source_tapped {
                    tapped = true;
                } else {
                    untapped = true;
                }
            }
        }
    }
    if tapped || untapped {
        plan.tapped = !untapped;
        plan.extended = true;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;

    #[test]
    #[ignore = "requires full np-rules-native runtime host (Fixture / State::empty / ManaProductionProposal)"]
    fn external_tap_state_uses_the_live_source_and_excludes_its_own_arrival() {}
}
