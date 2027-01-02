//! Select one replacement-aware exile cohort without disclosing hand contents prematurely.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use crate::compat::invalid_state;
use crate::host::{CharacteristicRead, EffectsZonesHost};
use np_card_program::artifacts::CardType;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::zone::ZoneProposal;
use np_rules_state_data::scheduler::{StackEntry, StackKind};
use np_rules_state_data::state::{State, Zone};
use np_rules_state_data::wire::Error;

pub(super) fn proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    include_artifacts_creatures_and_lands: bool,
) -> Result<Vec<ZoneProposal>, Error> {
    if catalog.schema_version() < 6
        || entry.object.kind != StackKind::Spell
        || !entry.object.targets.is_empty()
    {
        return Err(invalid_state(
            "mixed-zone exile requires an untargeted V6 spell",
        ));
    }
    let mut result = Vec::new();
    if include_artifacts_creatures_and_lands {
        let read = CharacteristicRead::new(host, state, catalog);
        for card in state.battlefield().filter(|card| !card.phased_out) {
            let object = card.reference();
            if read.current(object)?.is_some_and(|facts| {
                [CardType::Artifact, CardType::Creature, CardType::Land]
                    .iter()
                    .any(|card_type| facts.has_type(*card_type))
            }) {
                result.push(super::zone_proposal_for(
                    state,
                    entry,
                    object,
                    Zone::Exile,
                    None,
                )?);
            }
        }
    }
    for seat in host.apnap_order(state) {
        for zone in [Zone::Hand, Zone::Graveyard] {
            for &id in state.objects_in(seat, zone) {
                let card = state
                    .card(id)
                    .ok_or_else(|| invalid_state("exile lost an owned card"))?;
                if card.kind.is_card() {
                    result.push(super::zone_proposal_for(
                        state,
                        entry,
                        card.reference(),
                        Zone::Exile,
                        None,
                    )?);
                }
            }
        }
    }
    Ok(result)
}
