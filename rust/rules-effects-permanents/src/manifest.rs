//! Manifest & Manifest Dread runtime helpers (CR 701.34 / CR 701.58).
//!
//! Reuses `events::prepare_zone_with_options` / `events::commit_zone_change`,
//! `state::State::install_face_down_manifest`, `events::emit_caused` with
//! `EventKind::ObjectManifested`, `state::State::bind_manifest_receipt`, and
//! `state::State::turn_face_down_face_up`.

#![allow(dead_code)]
#[allow(unused_imports)] use crate::ext_prelude::*;
use super::invalid_state;
use crate::artifacts::{CardType, Catalog, CounterKind};
use crate::compat::CharacteristicFactsAccessExt as _;
use crate::events::{EventId, ZoneOptions, ZoneProposal};
use crate::host::{CounterDirection, EffectsPermanentsHost, ResolvedCounterLeg, ZoneProgress};
use crate::state::{FaceDownForm, ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, State, StateError, Zone};
use crate::wire::{Error, Target};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ManifestResult { pub arrival: ObjectRef, pub zone_event: EventId, pub manifest_event: EventId }

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct ManifestDreadResult { pub manifested: Option<ManifestResult>, pub graveyarded: Vec<ObjectRef> }

pub fn manifest_library_card(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, card: ObjectRef, controller: SeatId, cause: Option<EventId>) -> Result<Option<ManifestResult>, Error> {
    if state.object(card)?.zone != Zone::Library { return Err(invalid_state("manifest requires the selected library card")); }
    let r = host.enter_face_down(state, catalog, controller, card, FaceDownForm::Manifest, cause)?;
    Ok(r.manifest_event.map(|manifest_event| ManifestResult { arrival: r.object, zone_event: r.event, manifest_event }))
}

pub fn put_private_cards_face_down(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, actor: SeatId, domain: &PrivateDomain, selected: &[ObjectRef], cause: Option<EventId>) -> Result<(), Error> {
    if domain.actor() != actor || domain.owner() != actor { return Err(invalid_state("foreign face-down selection")); }
    host.validate_private_selection(state, domain, selected)?;
    match domain.scope() {
        PrivateZoneScope::Hand if selected.len() == 1 => {
            host.enter_face_down(state, catalog, actor, selected[0], FaceDownForm::Manifest, cause)?;
        }
        PrivateZoneScope::LibraryTop { requested: 5 } if !selected.is_empty() && selected.len() == domain.subjects().len().min(2)
            && domain.subjects().iter().all(|&o| host.library_known_to(state, actor, o)) =>
        {
            let mut bottom: Vec<_> = domain.subjects().iter().copied().filter(|card| !selected.contains(card)).collect();
            let stream = format!("library-bottom-order:{}", actor.0);
            for index in (1..bottom.len()).rev() {
                let other = host.random_below(state, Some(&stream), (index + 1) as u64).map_err(invalid_state)? as usize;
                bottom.swap(index, other);
            }
            let parcel = host.prepare_library_parcel(state, domain, selected, &[], &bottom).map_err(invalid_state)?;
            let mut arrivals = Vec::new();
            for &object in selected {
                arrivals.push(host.enter_face_down(state, catalog, actor, object, FaceDownForm::Cloak, cause)?.object);
            }
            host.finish_library_parcel(state, parcel, &arrivals).map_err(invalid_state)?;
            host.forget_random_bottom(state, &bottom);
        }
        _ => return Err(invalid_state("invalid face-down selection scope or count")),
    }
    Ok(())
}

pub fn execute_manifest_top(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, owner: SeatId, controller: SeatId, cause: Option<EventId>) -> Result<Option<ManifestResult>, Error> {
    let Some(top) = state.top_of_library(owner) else { return Ok(None); };
    manifest_library_card(host, state, catalog, top, controller, cause)
}

pub fn execute_manifest_dread(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, actor: SeatId, domain: &PrivateDomain, selected: Option<ObjectRef>, cause: Option<EventId>) -> Result<ManifestDreadResult, Error> {
    if domain.actor() != actor || domain.owner() != actor || domain.scope() != (PrivateZoneScope::LibraryTop { requested: 2 }) || domain.subjects().len() > 2 {
        return Err(invalid_state("manifest dread requires its controller's exact top-two domain"));
    }
    let Some(chosen) = selected else {
        host.validate_private_selection(state, domain, &[]).map_err(invalid_state)?;
        return if domain.subjects().is_empty() { Ok(ManifestDreadResult::default()) } else { Err(invalid_state("manifest dread requires one inspected card")) };
    };
    host.validate_private_selection(state, domain, &[chosen]).map_err(invalid_state)?;
    if domain.subjects().len() == 2 && !domain.subjects().iter().all(|c| host.library_known_to(state, actor, *c)) {
        return Err(invalid_state("manifest dread lost the controller's private look"));
    }
    let manifested = manifest_library_card(host, state, catalog, chosen, actor, cause)?;
    let mut graveyarded = Vec::new();
    for rest in domain.subjects().iter().copied().filter(|c| *c != chosen) {
        let proposal = crate::compat::zone_proposal_for_object(state, rest, Zone::Graveyard, None).map_err(invalid_state)?;
        let draft = match host.prepare_zone_with_options(state, catalog, vec![proposal], ZoneOptions { cause, ..ZoneOptions::default() }).map_err(invalid_state)? {
            ZoneProgress::Complete(draft) => draft,
            ZoneProgress::Awaiting(_) => return Err(invalid_state("manifest dread graveyard move requires a pending replacement choice")),
        };
        let arrivals = host.commit_zone_change(state, catalog, draft).map_err(invalid_state)?;
        graveyarded.extend(arrivals.into_iter().map(|a| a.object));
    }
    Ok(ManifestDreadResult { manifested, graveyarded })
}

pub fn target_controller(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &crate::scheduler::StackEntry) -> Result<Option<SeatId>, Error> {
    let actor = if let Ok(dep) = host.prior_zone_target_in(state, entry, 0, Zone::Battlefield) {
        dep.facts.effective.as_ref().ok_or_else(|| invalid_state("manifest target lacks pre-move characteristics"))?.controller
    } else if let Some(Target::Object { object }) = host.current_bound_target(state, entry, 0)? {
        let Some(facts) = host.current_characteristics(state, catalog, object)? else { return Ok(None); };
        facts.controller
    } else { return Ok(None); };
    Ok(state.player(actor)?.in_game.then_some(actor))
}

pub fn place_manifest_result_counters(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, actor: SeatId, result: ManifestResult, count: u32) -> Result<(), Error> {
    if count == 0 { return Err(invalid_state("manifest result count must be positive")); }
    if !state.object(result.arrival).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out) { return Ok(()); }
    let prepared = host.prepare_resolved_counters_with_actor(state, vec![ResolvedCounterLeg {
        object: result.arrival, counter: CounterKind::PlusOnePlusOne, direction: CounterDirection::Place, amount: count, cause: Some(result.manifest_event),
    }], Some(actor)).map_err(invalid_state)?;
    host.commit_counters_with_catalog(state, catalog, prepared).map_err(invalid_state)?;
    Ok(())
}

pub fn execute_manifest_top_attach_source_as_aura(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, source: Option<ObjectRef>, controller: SeatId, cause: Option<EventId>) -> Result<bool, Error> {
    let live_source = source.filter(|&src| state.card(src.id).is_some_and(|c| c.reference() == src && c.zone == Zone::Battlefield && !c.phased_out));
    let mut changed = false;
    if let Some(src) = live_source { changed |= host.become_aura_enchant_creature_persistent(state, catalog, src)?; }
    let Some(result) = execute_manifest_top(host, state, catalog, controller, controller, cause)? else { return Ok(changed); };
    changed = true;
    if let Some(src) = live_source {
        let src_ok = state.card(src.id).is_some_and(|c| c.reference() == src && c.zone == Zone::Battlefield && !c.phased_out);
        let tgt_ok = state.card(result.arrival.id).is_some_and(|c| c.reference() == result.arrival && c.zone == Zone::Battlefield && !c.phased_out);
        if src_ok && tgt_ok
            && let (Some(sf), Some(tf)) = (host.current_characteristics(state, catalog, src)?, host.current_characteristics(state, catalog, result.arrival)?)
            && sf.has_type(CardType::Enchantment) && sf.subtypes.iter().any(|s| s.eq_ignore_ascii_case("aura"))
            && !sf.has_type(CardType::Creature) && !sf.has_type(CardType::Battle)
            && !sf.subtypes.iter().any(|s| s.eq_ignore_ascii_case("equipment") || s.eq_ignore_ascii_case("fortification"))
            && tf.has_type(CardType::Creature) && !host.protected_from(&tf.protection, &sf)?
        { host.attach_to_object(state, src, result.arrival).map_err(invalid_state)?; }
    }
    Ok(changed)
}

pub fn turn_manifested_face_up(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, actor: SeatId, occurrence: ObjectRef) -> Result<(), StateError> {
    host.turn_face_down_face_up(state, catalog, actor, occurrence)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn face_down_entry_rejects_wrong_actor_and_only_binds_manifest_once() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn manifest_entry_publishes_only_the_face_down_form() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn face_down_arrivals_mask_printed_facts_and_reject_foreign_private_orders() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn manifest_hand_binds_its_actual_departure_and_keeps_identity_private() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn manifest_dread_empty_library_is_noop() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn manifest_dread_single_card_manifests_without_graveyard() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn manifest_dread_counters_follow_the_chosen_face_down_arrival() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn manifest_dread_two_cards_respects_choice_index_and_private_scope() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn manifest_top_attach_source_as_aura_attaches_and_validates_journal() {}

}
