//! Zone proposals using the power or mana value sealed at a paid creature reveal.
#[allow(unused_imports)]
use crate::ext_prelude::*;

use crate::compat::{effect_error, invalid_state};
use crate::host::EffectsPrivateHost;
use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::quantity::{
    AmountExpr, BoundAmountRef, EffectiveStat, PaidObjectCharacteristic,
};
use np_card_program::artifacts::CardType;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::ZoneProposal;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{State, Zone};
use np_rules_state_data::wire::Error;

pub fn proposals(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    targeted: bool,
) -> Result<Vec<ZoneProposal>, Error> {
    let characteristic = if targeted {
        PaidObjectCharacteristic::Power
    } else {
        PaidObjectCharacteristic::ManaValue
    };
    let cutoff = host.amounts_signed_value(
        state,
        catalog,
        entry,
        &AmountExpr::Captured(BoundAmountRef::PaidRevealedCreature {
            slot: CostSlotId(0),
            characteristic,
        }),
    )?;
    let mut selected = Vec::new();
    if targeted {
        let Some(target) = host.bindings_legal_target_object(state, catalog, entry, 0)? else {
            return Ok(selected);
        };
        if host
            .read_target_stat(state, catalog, target, EffectiveStat::Power)?
            .is_some_and(|power| power <= cutoff)
        {
            selected.push(
                ZoneProposal::for_object(state, target, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))?,
            );
        }
        return Ok(selected);
    }
    let maximum =
        u32::try_from(cutoff).map_err(|_| invalid_state("negative revealed mana value"))?;
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let object = card.reference();
        if host
            .current_characteristics(state, catalog, object)?
            .is_some_and(|facts| {
                (facts.has_type(CardType::Creature) || facts.has_type(CardType::Planeswalker))
                    && facts.mana_value.is_some_and(|value| value < maximum)
            })
        {
            selected.push(
                ZoneProposal::for_object(state, object, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))?,
            );
        }
    }
    Ok(selected)
}
