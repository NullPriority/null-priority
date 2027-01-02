//! Non-targeted Aura placement on the original creature-arrival incarnation.
use crate::artifacts::{AuraEnchant, CardDefinition, CardType, Catalog};
use crate::events::{EventKind, ZoneProposal};
use crate::host::{AuraEntry, AuraEntryProgress, EffectsPermanentsHost, PreparedAuraAttachment, ZoneDraft};
use crate::scheduler::StackEntry;
use crate::state::{Card, SeatId, State, Zone};
use crate::wire::Error;
use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::compat::CharacteristicFactsAccessExt as _;

fn graveyard_aura_enchant<'a>(def: &'a CardDefinition, card: &Card) -> Option<&'a AuraEnchant> {
    if card.face_down { None } else { def.aura_enchant.as_ref() }
}

fn placement<'a>(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry, minimum: u32, controller: Option<SeatId>, catalog: &'a Catalog) -> Result<Option<(&'a AuraEnchant, PreparedAuraAttachment)>, Error> {
    let (entrant, _) = host.bound_entry_controller(state, entry)?;
    let cause = entry.trigger_occurrence.ok_or_else(|| invalid_state("missing Aura return arrival receipt"))?.cause;
    if !matches!(host.event_at(state, cause).map(|e| &e.kind),
        Some(EventKind::ZoneChanged { entry: Some(facts), .. })
            if facts.reference == entrant && facts.has_type(CardType::Creature) && facts.mana_value.is_some_and(|m| m >= minimum))
    { return Err(invalid_state("Aura return lost its original creature arrival facts")); }
    let source = entry.object.source.ok_or_else(|| invalid_state("missing graveyard Aura source"))?;
    let Ok(card) = state.object(source) else { return Ok(None); };
    if card.zone != Zone::Graveyard || card.owner != entry.object.controller
        || !state.object(entrant).is_ok_and(|h| h.zone == Zone::Battlefield && !h.phased_out) { return Ok(None); }
    let spec = catalog.card(&card.definition).and_then(|def| graveyard_aura_enchant(def, card))
        .ok_or_else(|| invalid_state("graveyard source is missing its Enchant restriction"))?;
    let controller = controller.unwrap_or(card.owner);
    match host.prepare_aura_entry(state, catalog, spec, source, controller, AuraEntry::EffectRecipient(entrant))? {
        AuraEntryProgress::Attach(attachment) => Ok(Some((spec, attachment))),
        AuraEntryProgress::NoEntry(_) => Ok(None),
        AuraEntryProgress::Choose(_) => Err(invalid_state("graveyard Aura cannot choose another host")),
    }
}

pub fn proposals(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, minimum: u32) -> Result<Vec<ZoneProposal>, Error> {
    let Some((_, placement)) = placement(host, state, entry, minimum, None, catalog)? else { return Ok(vec![]); };
    Ok(vec![crate::compat::zone_proposal_for_object(state, placement.source, Zone::Battlefield, Some(entry.object.controller)).map_err(|e| effect_error(entry, e))?])
}

pub fn commit(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, minimum: u32, draft: ZoneDraft) -> Result<EffectProgress, Error> {
    let source = entry.object.source.ok_or_else(|| invalid_state("missing graveyard Aura source"))?;
    if let Some(controller) = host.zone_draft_single_battlefield_arrival_controller(&draft, source, entry.object.controller) {
        let Some((spec, placement)) = placement(host, state, entry, minimum, Some(controller), catalog)? else { return Ok(completed(false)); };
        host.commit_zone_change_attached(state, catalog, draft, spec, placement).map_err(|e| effect_error(entry, e))?;
    } else {
        host.commit_zone_change(state, catalog, draft).map_err(|e| effect_error(entry, e))?;
    }
    Ok(completed(true))
}
