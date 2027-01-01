//! Non-targeted Aura placement on the original creature-arrival incarnation.

use crate::game::artifacts::CardDefinitionExt as _;
use crate::game::artifacts::{AuraEnchant, CardType, Catalog};
use crate::game::attachments::{AuraEntry, AuraEntryProgress, PreparedAuraAttachment, prepare_aura_entry};
use crate::game::events::{self, EventKind, ZoneDraft, ZoneProposal};
use crate::game::scheduler::StackEntry;
use crate::game::state::{State, Zone};
use crate::game::wire::Error;

use super::{EffectProgress, bindings, completed, effect_error, invalid_state};

fn placement<'a>(
    state: &State, catalog: &'a Catalog, entry: &StackEntry, minimum: u32, controller: Option<crate::game::state::SeatId>,
) -> Result<Option<(&'a AuraEnchant, PreparedAuraAttachment)>, Error> {
    let (entrant, _) = bindings::bound_entry_controller(state, entry)?;
    let cause = entry.trigger_occurrence.ok_or_else(|| invalid_state("missing Aura return arrival receipt"))?.cause;
    if !matches!(events::event_at(state, cause).map(|event| &event.kind),
        Some(EventKind::ZoneChanged { entry: Some(facts), .. })
            if facts.reference == entrant && facts.has_type(CardType::Creature)
                && facts.mana_value.is_some_and(|mana| mana >= minimum))
    {
        return Err(invalid_state("Aura return lost its original creature arrival facts"));
    }
    let source = entry.object.source.ok_or_else(|| invalid_state("missing graveyard Aura source"))?;
    let Ok(card) = state.object(source) else { return Ok(None); };
    if card.zone != Zone::Graveyard || card.owner != entry.object.controller
        || !state.object(entrant).is_ok_and(|host| host.zone == Zone::Battlefield && !host.phased_out)
    {
        return Ok(None);
    }
    let spec = catalog.card(&card.definition).and_then(|def| def.live_aura_enchant(card))
        .ok_or_else(|| invalid_state("graveyard source is missing its Enchant restriction"))?;
    let controller = controller.unwrap_or(card.owner);
    match prepare_aura_entry(state, catalog, spec, source, controller, AuraEntry::EffectRecipient(entrant))? {
        AuraEntryProgress::Attach(attachment) => Ok(Some((spec, attachment))),
        AuraEntryProgress::NoEntry(_) => Ok(None),
        AuraEntryProgress::Choose(_) => Err(invalid_state("graveyard Aura cannot choose another host")),
    }
}

pub(super) fn proposals(
    state: &State, catalog: &Catalog, entry: &StackEntry, minimum: u32,
) -> Result<Vec<ZoneProposal>, Error> {
    let Some((_, placement)) = placement(state, catalog, entry, minimum, None)? else { return Ok(vec![]); };
    Ok(vec![ZoneProposal::for_object(state, placement.source, Zone::Battlefield,
        Some(entry.object.controller)).map_err(|error| effect_error(entry, error))?])
}

pub(super) fn commit(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, minimum: u32, draft: ZoneDraft,
) -> Result<EffectProgress, Error> {
    let source = entry.object.source.ok_or_else(|| invalid_state("missing graveyard Aura source"))?;
    if let Some(controller) = draft.single_battlefield_arrival_controller(source, entry.object.controller) {
        let Some((spec, placement)) = placement(state, catalog, entry, minimum, Some(controller))?
            else { return Ok(completed(false)); };
        events::commit_zone_change_attached(state, catalog, draft, spec, placement)
            .map_err(|error| effect_error(entry, error))?;
    } else {
        events::commit_zone_change(state, catalog, draft).map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(true))
}
