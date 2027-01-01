//! Simultaneous public cohorts with source-linked exile custody.

use super::{bindings, effect_error, invalid_artifact, zone_results};
use crate::game::artifacts::action_targets::TargetGroup;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::ZoneProposal;
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::{State, Zone};
use crate::game::wire::Error;

pub(in crate::game::effects) fn announced_opponent_exile_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    if entry.object.kind != StackKind::TriggeredAbility {
        return Err(invalid_artifact(
            "announced opponent exile needs an entry trigger",
        ));
    }
    let Some(ability) = super::super::resolution_ability(catalog, entry)? else {
        return Err(invalid_artifact(
            "announced opponent exile lost its authored trigger",
        ));
    };
    let [group] = ability.target_groups.as_slice() else {
        return Err(invalid_artifact(
            "announced opponent exile needs its one target group",
        ));
    };
    if *group != TargetGroup::opposing_nonlands_per_controller() {
        return Err(invalid_artifact(
            "announced opponent exile changed its target group",
        ));
    }
    zone_results::retained_controller_moves(state, catalog, entry, group, Zone::Exile)
}

pub(in crate::game::effects) fn graveyard_creature_exile_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    require_untargeted_spell(entry)?;
    let read = CharacteristicRead::new(state, catalog);
    let mut proposals = Vec::new();
    for owner in state.live_seats() {
        for &id in state.objects_in(owner, Zone::Graveyard) {
            let Some(card) = state.card(id) else { continue };
            let object = card.reference();
            if card.physical.is_some()
                && read
                    .current(object)?
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
            {
                proposals.push(
                    ZoneProposal::for_object(state, object, Zone::Exile, None)
                        .map_err(|error| effect_error(entry, error))?,
                );
            }
        }
    }
    Ok(proposals)
}

pub(in crate::game::effects) fn battlefield_creature_sacrifice_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    require_untargeted_spell(entry)?;
    let read = CharacteristicRead::new(state, catalog);
    let mut proposals = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let object = card.reference();
        if read
            .current(object)?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            proposals.push(
                ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                    .map_err(|error| effect_error(entry, error))?,
            );
        }
    }
    Ok(proposals)
}

fn require_untargeted_spell(entry: &StackEntry) -> Result<(), Error> {
    if entry.object.kind == StackKind::Spell
        && entry.object.targets.is_empty()
        && bindings::declared_target_groups(entry)?.is_empty()
    {
        Ok(())
    } else {
        Err(invalid_artifact(
            "graveyard exchange requires an untargeted resolving spell",
        ))
    }
}
