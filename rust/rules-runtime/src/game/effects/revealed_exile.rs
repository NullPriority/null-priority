//! Zone proposals using the power or mana value sealed at a paid creature reveal.
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef, PaidObjectCharacteristic};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::ZoneProposal;
use crate::game::scheduler::StackEntry;
use crate::game::state::{State, Zone};
use crate::game::wire::Error;

pub(super) fn proposals(
    state: &State, catalog: &Catalog, entry: &StackEntry, targeted: bool,
) -> Result<Vec<ZoneProposal>, Error> {
    use crate::game::artifacts::cost::CostSlotId;

    let characteristic = if targeted { PaidObjectCharacteristic::Power } else { PaidObjectCharacteristic::ManaValue };
    let cutoff = super::amounts::signed_value(state, catalog, entry, &AmountExpr::Captured(
        BoundAmountRef::PaidRevealedCreature { slot: CostSlotId(0), characteristic },
    ))?;
    let mut selected = Vec::new();
    if targeted {
        let Some(target) = super::bindings::legal_target_object(state, catalog, entry, 0)?
        else { return Ok(selected); };
        if crate::game::layers::read_target_stat(state, catalog, target,
            crate::game::artifacts::quantity::EffectiveStat::Power)?.is_some_and(|power| power <= cutoff)
        {
            selected.push(ZoneProposal::for_object(state, target, Zone::Exile, None)
                .map_err(|error| super::effect_error(entry, error))?);
        }
        return Ok(selected);
    }
    let maximum = u32::try_from(cutoff).map_err(|_| super::invalid_state("negative revealed mana value"))?;
    let live = crate::game::layers::CharacteristicRead::new(state, catalog);
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let object = card.reference();
        if live.current(object)?.is_some_and(|facts|
            (facts.has_type(CardType::Creature) || facts.has_type(CardType::Planeswalker))
                && facts.mana_value.is_some_and(|value| value < maximum))
        {
            selected.push(ZoneProposal::for_object(state, object, Zone::Exile, None)
                .map_err(|error| super::effect_error(entry, error))?);
        }
    }
    Ok(selected)
}
