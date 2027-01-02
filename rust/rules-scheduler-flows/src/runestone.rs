#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::scheduler::runestone::{Window, Phase};

use super::{
    NativeDecisionReceipt, PendingKind, SchedulerEvent, StackEntry, StackKind,
    child_cast::{self, ChildAuthority, ChildMana, ChildRequest},
    entry, invalid_state, stack, turn,
};
use crate::game::artifacts::{CardLayout, CardType, Catalog, Operation};
use crate::game::effects::dungeon::{DungeonId, DungeonRoomRef};
use crate::game::events::{
    self, EventId, EventKind, ExileFace, ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal,
};
use crate::host::{DepartureDemand, PaymentQuote, SchedulerFlowsHost, Work, ZoneDraft, ZoneProgress};
use crate::game::state::{
    FaceState, ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, StackId, State, Zone,
};
use crate::game::wire::{Action, Error, Offer, OfferId, Selection};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const ROOM: DungeonRoomRef = DungeonRoomRef::new(DungeonId::MadMage, 5);
const LIMIT: usize = 2;


pub fn is_program(catalog: &Catalog, program: &super::ProgramRef) -> bool {
    catalog.dungeon_room(ROOM).is_some_and(|(card, ability)| {
        card.id == program.card
            && program.ability.as_ref() == Some(&ability.id)
            && ability.instructions == [Operation::DungeonRunestoneCaverns]
    })
}

pub fn is_room(catalog: &Catalog, parent: &StackEntry) -> bool {
    parent.object.kind == StackKind::TriggeredAbility
        && parent.instruction == 0
        && is_program(catalog, &parent.object.program)
}

fn room_announcement(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    id: StackId,
    announcement: EventId,
) -> Result<(SeatId, ObjectRef, EventId), Error> {
    let bad = || invalid_state("Runestone lost its original room announcement");
    let (seal_id, controller, source, entered) =
        host.dungeon_disclosure_announcement(state, catalog, id, ROOM).ok_or_else(bad)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded { disclosure: Some(public), .. }) =
        &events::event_at(state, announcement).ok_or_else(bad)?.kind else { return Err(bad()); };
    if seal_id != announcement || catalog.schema_version() != 6 || !is_program(catalog, &public.program) {
        return Err(bad());
    }
    Ok((controller, source, entered))
}

pub fn disclosed_copy(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
) -> bool {
    is_room(catalog, entry)
        && host
            .dungeon_disclosure_copy_predecessor(
                state,
                catalog,
                entry.id,
                entry.object.controller,
                entry.public_announcement,
            )
            .is_some()
        && entry.object.source == Some(source)
}

fn exact_parent<'a>(
    host: &dyn SchedulerFlowsHost,
    state: &'a State,
    catalog: &Catalog,
    window: &Window,
) -> Result<&'a StackEntry, Error> {
    let entry = stack(state)
        .iter()
        .find(|item| item.id == window.parent)
        .ok_or_else(|| invalid_state("Runestone parent left the stack"))?;
    let (actor, source, cause) =
        room_announcement(host, state, catalog, window.parent, window.announcement)?;
    let suffix_ok = match &window.phase {
        Phase::Exile(_) => stack(state).last() == Some(entry),
        Phase::Play { exposure } | Phase::Land { exposure, .. } => {
            child_cast::holds_runestone_suffix(state, entry, *exposure)
                && sealed_close(state, window.parent, *exposure, *exposure).is_none()
        }
    };
    if !suffix_ok
        || !is_room(catalog, entry)
        || !entry.targets_checked
        || stack(state)
            .iter()
            .any(|other| other.id != entry.id && other.targets_checked)
        || entry.public_announcement != Some(window.announcement)
        || entry.object.controller != actor
        || entry.object.source != Some(source)
        || !entry.reflexive_body.is_empty()
        || !entry.object.targets.is_empty()
        || entry.paid_cost.is_some()
        || entry.previous_effect_result.is_some()
        || if entry.is_copy {
            entry.trigger_occurrence.is_some()
                || !disclosed_copy(host, state, catalog, entry, source)
        } else {
            entry.trigger_occurrence.map(|receipt| receipt.cause) != Some(cause)
        }
        || turn(state).priority.is_some()
        || !state.scheduler.passes.is_empty()
    {
        return Err(invalid_state(
            "Runestone resolving cursor or room identity changed",
        ));
    }
    Ok(entry)
}

pub fn has_distinct_domain<T: Eq>(items: &[T]) -> bool {
    items.len() <= LIMIT && (items.len() < 2 || items[0] != items[1])
}

fn exposed<'a>(
    host: &dyn SchedulerFlowsHost,
    state: &'a State,
    catalog: &Catalog,
    parent: StackId,
    announcement: EventId,
    exposure: EventId,
) -> Result<&'a [ExileFace], Error> {
    let (actor, _, _) = room_announcement(host, state, catalog, parent, announcement)?;
    let bad = || invalid_state("Runestone lost its exact face-up exiled cohort");
    let row = events::event_at(state, exposure).ok_or_else(bad)?;
    let EventKind::FaceUpExiled {
        actor: seat,
        contents,
        price: PermittedPlayPrice::Printed,
        duration: PlayPermissionDuration::ThisTurn,
        ..
    } = &row.kind
    else {
        return Err(bad());
    };
    let refs: Vec<_> = contents.iter().map(|face| face.object).collect();
    if *seat != actor
        || row.cause != Some(announcement)
        || exposure <= announcement
        || !has_distinct_domain(&refs)
        || events::events_after(state, announcement)
            .iter()
            .filter(|candidate| {
                candidate.cause == Some(announcement)
                    && matches!(&candidate.kind, EventKind::FaceUpExiled { .. })
            })
            .count()
            != 1
    {
        return Err(bad());
    }
    for face in contents {
        let previous = ObjectRef {
            id: face.object.id,
            incarnation: face.object.incarnation.checked_sub(1).ok_or_else(bad)?,
        };
        let departure = events::departure(state, previous).ok_or_else(bad)?;
        if departure.before.object != previous
            || departure.before.origin != Zone::Library
            || departure.before.owner != actor
            || departure.before.definition != face.definition
            || departure.arrival != face.object
            || departure.destination != Zone::Exile
            || departure.event >= exposure
            || !events::event_at(state, departure.event)
                .is_some_and(|row| row.cause == Some(announcement))
        {
            return Err(bad());
        }
    }
    Ok(contents)
}

pub fn printed_cast_price(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: StackId,
    announcement: EventId,
    actor: SeatId,
    exposure: EventId,
    source: ObjectRef,
    face_state: FaceState,
    method: crate::game::artifacts::CastMethod,
    symbol: Option<crate::game::artifacts::cost::PrintedSymbolPayment>,
) -> Result<ChildMana, Error> {
    let (owner, _, _) = room_announcement(host, state, catalog, parent, announcement)?;
    let face = exposed(host, state, catalog, parent, announcement, exposure)?
        .iter()
        .find(|face| face.object == source)
        .ok_or_else(|| invalid_state("Card is outside Runestone's exact cohort"))?;
    let card = catalog
        .card(&face.definition)
        .ok_or_else(|| invalid_state("Exiled definition vanished"))?;
    if owner != actor {
        return Err(invalid_state(
            "Runestone cast differs from the owning room controller",
        ));
    }
    let mut prices = host.resolution_paid_spell_faces(card).into_iter()
        .filter(|(face, _, _, price_method)| *face == face_state && *price_method == method);
    let (_, spell, base, _) = prices.next()
        .ok_or_else(|| invalid_state("Selected face does not carry the declared price"))?;
    let costs = spell.costs.as_ref();
    if prices.next().is_some() || !host.runestone_symbols(spell, method)?.contains(&symbol) {
        return Err(invalid_state("Runestone price differs from the selected face"));
    }
    Ok(ChildMana::PrintedFace {
        face: face_state,
        base: base.clone(),
        x_units: costs.map_or(0, |price| price.x_units),
        method,
        symbol,
    })
}

fn options(cause: EventId) -> ZoneOptions {
    ZoneOptions {
        cause: Some(cause),
        ..ZoneOptions::default()
    }
}

fn proposals(
    state: &State,
    actor: SeatId,
    objects: &[ObjectRef],
    destination: Zone,
) -> Result<Vec<ZoneProposal>, Error> {
    objects
        .iter()
        .map(|&source| {
            ZoneProposal::for_object(
                state,
                source,
                destination,
                (destination == Zone::Battlefield).then_some(actor),
            )
            .map_err(Error::from)
        })
        .collect()
}

fn commit_moves(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    originals: &[ObjectRef],
) -> Result<Vec<ZoneArrival>, Error> {
    let demands = originals
        .iter()
        .copied()
        .map(|source| (source, DepartureDemand::default()))
        .collect::<BTreeMap<_, _>>();
    host.commit_zone_change_with_demands(state, catalog, draft, demands)
}

pub fn begin(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    parent: &StackEntry,
) -> Result<Work, Error> {
    let announcement = parent
        .public_announcement
        .ok_or_else(|| invalid_state("Runestone has no announcement"))?;
    let (actor, _, _) = room_announcement(host, state, catalog, parent.id, announcement)?;
    let originals = host.scry_candidates(state, actor, LIMIT)?;
    if originals.is_empty() {
        return host.finish_resolution_flag(catalog, state, parent, true);
    }
    let moves = proposals(state, actor, &originals, Zone::Exile)?;
    let progress = host.prepare_zone_with_options(state, catalog, moves, options(announcement))?;
    continue_exile(host, state, catalog, parent, announcement, &originals, progress)
}

fn continue_exile(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    parent: &StackEntry,
    announcement: EventId,
    originals: &[ObjectRef],
    progress: ZoneProgress,
) -> Result<Work, Error> {
    let phase = match progress {
        ZoneProgress::Awaiting(zone) => Phase::Exile(zone),
        ZoneProgress::Complete(draft) => {
            let moves = commit_moves(host, state, catalog, draft, originals)?;
            let reveal = host.publish_face_up_exile_with_duration(
                state,
                parent.object.controller,
                &moves,
                Some(announcement),
                np_rules_state_data::state::PermittedPlayPrice::Printed,
                np_rules_state_data::state::PlayPermissionDuration::ThisTurn,
            )?;
            // The disclosure proves this resolution's cohort. It is never banked as a play grant.
            Phase::Play {
                exposure: reveal,
            }
        }
    };
    issue(
        host,
        state,
        catalog,
        Window {
            parent: parent.id,
            announcement,
            phase,
        },
    )
}

fn child_request(
    source: ObjectRef,
    exposure: EventId,
    face: FaceState,
    method: crate::game::artifacts::CastMethod,
    symbol: Option<crate::game::artifacts::cost::PrintedSymbolPayment>,
) -> ChildRequest {
    ChildRequest {
        source,
        origin: Zone::Exile,
        limit: u32::MAX,
        authority: ChildAuthority::Runestone { exposure, face, method, symbol },
    }
}

fn declared_child(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    announcement: EventId,
    exposure: EventId,
    source: ObjectRef,
    ability: &str,
    offer: &Offer,
) -> Result<ChildRequest, Error> {
    let card = state.object(source)?;
    let definition = catalog
        .card(&card.definition)
        .ok_or_else(|| invalid_state("Exiled definition vanished"))?;
    if !unspent(state, exposure, source)
        || !events::event_at(state, exposure).is_some_and(|row| row.cause == Some(announcement))
    {
        return Err(invalid_state(
            "Cast no longer selects its retained Runestone card",
        ));
    }
    let mut matching = host.resolution_paid_spell_faces(definition)
        .into_iter()
        .filter(|(_, spell, _, _)| spell.id == ability);
    let (face, spell, _, method) = matching
        .next()
        .ok_or_else(|| invalid_state("Runestone cast changed its selected face"))?;
    if matching.next().is_some() {
        return Err(invalid_state("Runestone cast face is ambiguous"));
    }
    let mut symbols = host.runestone_symbols(spell, method)?.into_iter()
        .filter(|symbol| host.matches_runestone_symbol(offer, *symbol));
    let symbol = symbols.next().ok_or_else(|| invalid_state("Runestone offer lost its printed-symbol branch"))?;
    if symbols.next().is_some() {
        return Err(invalid_state("Runestone printed-symbol branch is ambiguous"));
    }
    Ok(child_request(source, exposure, face, method, symbol))
}

pub fn unspent(state: &State, exposure: EventId, source: ObjectRef) -> bool {
    !child_cast::spent_runestone_source(state, exposure, source)
        && !events::events_after(state, exposure).iter().any(|row| {
            matches!(&row.kind, EventKind::Scheduler(SchedulerEvent::RunestoneLandPlayed {
                exposure: actual, source: played, ..
            }) if *actual == exposure && *played == source)
        })
}

pub fn land_window_open(active: SeatId, actor: SeatId, quota: u32) -> bool {
    active == actor && quota > 0
}

fn playable_land(state: &State, actor: SeatId, source: ObjectRef) -> bool {
    state.player(actor).is_ok_and(|player| {
        player.in_game && land_window_open(turn(state).active, actor, player.land_plays_remaining)
    }) && state.object(source).is_ok_and(|card| {
        card.owner == actor
            && card.zone == Zone::Exile
            && card.physical.is_some()
            && !card.face_down
            && !card.phased_out
    })
}

const LAND_FACE_SLOT: &str = "runestone_land_face";

fn permitted_land_faces(card: &crate::game::artifacts::CardDefinition) -> Vec<FaceState> {
    let mut faces = Vec::new();
    if card.has_type(CardType::Land) {
        faces.push(FaceState::Front);
    }
    if card.layout == CardLayout::ModalDfc && card.secondary_face.as_ref().is_some_and(|back| {
        back.card_types.contains(&CardType::Land) && back.aura_enchant.is_none()
    }) {
        faces.push(FaceState::Back);
    }
    faces
}

fn land_options(exposure: EventId, source: ObjectRef, face: FaceState) -> ZoneOptions {
    ZoneOptions {
        declared_back_land: (face == FaceState::Back).then_some(source),
        ..options(exposure)
    }
}

fn selected_land_face(
    host: &dyn SchedulerFlowsHost,
    offer: &Offer,
    selection: &Selection,
    allowed: &[FaceState],
) -> Result<FaceState, Error> {
    if allowed == [FaceState::Front] && selection.choices.is_empty() {
        return Ok(FaceState::Front);
    }
    let answer = host.exact_option_id(selection, LAND_FACE_SLOT)?;
    match answer.as_str() {
        "front" if allowed.contains(&FaceState::Front) => Ok(FaceState::Front),
        "back" if allowed.contains(&FaceState::Back) => Ok(FaceState::Back),
        _ => Err(invalid_state("Runestone land face changed its selected offer")),
    }
}

fn zone_offers(zone: &ZoneContinuation) -> Result<Vec<Offer>, Error> {
    Ok(vec![Offer {
        id: OfferId(0),
        action: Action::Choose,
        choices: vec![entry::zone_choice_slot(zone.choice())?],
    }])
}

pub fn offers(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    window: &Window,
    actor: SeatId,
) -> Result<Vec<Offer>, Error> {
    let parent = exact_parent(host, state, catalog, window)?;
    let owner = parent.object.controller;
    match &window.phase {
        Phase::Exile(zone) => {
            let top = host.scry_candidates(state, owner, LIMIT)?;
            if actor != zone.choice().actor
                || zone.options() != &options(window.announcement)
                || zone.proposals() != proposals(state, owner, &top, Zone::Exile)?.as_slice()
            {
                return Err(invalid_state("Runestone opening replacement changed"));
            }
            host.validate_zone_continuation(state, catalog, zone)?;
            zone_offers(zone)
        }
        Phase::Land {
            exposure,
            source,
            face,
            zone,
        } => {
            let faces = exposed(
                host,
                state,
                catalog,
                window.parent,
                window.announcement,
                *exposure,
            )?;
            let exact_land = faces
                .iter()
                .find(|face| face.object == *source)
                .and_then(|face| catalog.card(&face.definition))
                .is_some_and(|card| permitted_land_faces(card).contains(face));
            if !exact_land
                || actor != zone.choice().actor
                || !faces.iter().any(|face| face.object == *source)
                || !unspent(state, *exposure, *source)
                || !playable_land(state, owner, *source)
                || zone.options() != &land_options(*exposure, *source, *face)
                || zone.proposals()
                    != proposals(state, owner, &[*source], Zone::Battlefield)?.as_slice()
            {
                return Err(invalid_state("Runestone land replacement changed"));
            }
            host.validate_zone_continuation(state, catalog, zone)?;
            zone_offers(zone)
        }
        Phase::Play { exposure } => {
            if actor != owner {
                return Err(invalid_state("Runestone play offer changed controller"));
            }
            let mut result = vec![Offer {
                id: OfferId(0),
                action: Action::Choose,
                choices: Vec::new(),
            }];
            for face in exposed(
                host,
                state,
                catalog,
                window.parent,
                window.announcement,
                *exposure,
            )? {
                if !unspent(state, *exposure, face.object)
                    || !state
                        .object(face.object)
                        .is_ok_and(|card| card.zone == Zone::Exile && !card.face_down)
                {
                    continue;
                }
                let card = catalog
                    .card(&face.definition)
                    .ok_or_else(|| invalid_state("Exiled definition vanished"))?;
                if playable_land(state, owner, face.object) {
                    let land_faces = permitted_land_faces(card);
                    if !land_faces.is_empty() {
                        let choices = if land_faces == [FaceState::Front] { Vec::new() } else {
                            vec![crate::game::wire::ChoiceSlot {
                                id: LAND_FACE_SLOT.into(), min: 1, max: 1,
                                options: land_faces.into_iter().map(|face| crate::game::wire::ChoiceValue::Option {
                                    id: if face == FaceState::Back { "back" } else { "front" }.into(),
                                }).collect(),
                            }]
                        };
                        result.push(Offer {
                            id: OfferId(result.len() as u32),
                            action: Action::PlayLand { source: face.object },
                            choices,
                        });
                    }
                }
                for (spell_face, spell, _, method) in host.resolution_paid_spell_faces(card) {
                    for symbol in host.runestone_symbols(spell, method)? {
                        if let Some(mut offered) = child_cast::declare(
                            host, state, catalog, parent,
                            child_request(face.object, *exposure, spell_face, method, symbol),
                        )? {
                            offered.offer.id = OfferId(result.len() as u32);
                            result.push(offered.offer);
                        }
                    }
                }
            }
            Ok(result)
        }
    }
}

fn issue(host: &dyn SchedulerFlowsHost, state: &mut State, catalog: &Catalog, window: Window) -> Result<Work, Error> {
    let parent = exact_parent(host, state, catalog, &window)?.clone();
    let actor = match &window.phase {
        Phase::Exile(zone) | Phase::Land { zone, .. } => zone.choice().actor,
        Phase::Play { .. } => parent.object.controller,
    };
    let options = offers(host, state, catalog, &window, actor)?;
    if let Phase::Play { exposure } = window.phase
        && options.len() == 1
    {
        return close(host, state, catalog, &parent, exposure);
    }
    Ok(Work::Issue(actor, PendingKind::Runestone(Box::new(window))))
}

fn close(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    parent: &StackEntry,
    exposure: EventId,
) -> Result<Work, Error> {
    host.emit_caused_event(
        state,
        exposure,
        EventKind::Scheduler(SchedulerEvent::RunestoneClosed { parent: parent.id }),
    )?;
    host.finish_resolution_flag(catalog, state, parent, true)
}

pub fn quote_payment(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    window: &Window,
    offer: &Offer,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let (Phase::Play { exposure }, Action::Cast { source, ability }) =
        (&window.phase, &offer.action)
    else {
        return Err(invalid_state("Runestone quote does not name a spell"));
    };
    let parent = exact_parent(host, state, catalog, window)?;
    child_cast::quote_declared(
        host,
        state,
        catalog,
        parent,
        declared_child(
            host,
            state,
            catalog,
            window.announcement,
            *exposure,
            *source,
            ability,
            offer,
        )?,
        prefix,
    )
}

pub fn respond(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    window: Window,
    offer: &Offer,
    selection: &Selection,
    grant: &NativeDecisionReceipt,
) -> Result<Work, Error> {
    let parent = exact_parent(host, state, catalog, &window)?.clone();
    if !offers(host, state, catalog, &window, grant.actor())?
        .iter()
        .any(|present| present == offer)
        || !grant.matches_child_action(&offer.action)
    {
        return Err(invalid_state(
            "Runestone action differs from the accepted room decision",
        ));
    }
    match (window.phase, &offer.action) {
        (Phase::Play { exposure }, Action::Choose) => close(host, state, catalog, &parent, exposure),
        (Phase::Play { exposure }, Action::Cast { source, ability }) => {
            let request = declared_child(
                host,
                state,
                catalog,
                window.announcement,
                exposure,
                *source,
                ability,
                offer,
            )?;
            child_cast::cast_declared(host, state, catalog, &parent, request, selection, grant)?;
            issue(
                host,
                state,
                catalog,
                Window {
                    phase: Phase::Play { exposure },
                    ..window
                },
            )
        }
        (Phase::Play { exposure }, Action::PlayLand { source }) => {
            let actor = parent.object.controller;
            let card = catalog.card(&state.object(*source)?.definition)
                .ok_or_else(|| invalid_state("Runestone land lost its definition"))?;
            let face = selected_land_face(host, offer, selection, &permitted_land_faces(card))?;
            let moves = proposals(state, actor, &[*source], Zone::Battlefield)?;
            let progress = host.prepare_zone_with_options(
                state, catalog, moves, land_options(exposure, *source, face),
            )?;
            continue_land(
                host,
                state,
                catalog,
                &parent,
                window.announcement,
                exposure,
                *source,
                face,
                progress,
            )
        }
        (Phase::Exile(zone), Action::Choose) => {
            let originals = host.scry_candidates(state, parent.object.controller, LIMIT)?;
            let reply = entry::decode_zone_choice(zone.choice(), selection)?;
            let progress = host.resume_zone_change(state, catalog, zone, reply)?;
            continue_exile(
                host,
                state,
                catalog,
                &parent,
                window.announcement,
                &originals,
                progress,
            )
        }
        (
            Phase::Land {
                exposure,
                source,
                face,
                zone,
            },
            Action::Choose,
        ) => {
            let reply = entry::decode_zone_choice(zone.choice(), selection)?;
            let progress = host.resume_zone_change(state, catalog, zone, reply)?;
            continue_land(
                host,
                state,
                catalog,
                &parent,
                window.announcement,
                exposure,
                source,
                face,
                progress,
            )
        }
        _ => Err(invalid_state(
            "Runestone action does not match the current stage",
        )),
    }
}

fn continue_land(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    parent: &StackEntry,
    announcement: EventId,
    exposure: EventId,
    source: ObjectRef,
    face: FaceState,
    progress: ZoneProgress,
) -> Result<Work, Error> {
    let phase = match progress {
        ZoneProgress::Awaiting(zone) => Phase::Land {
            exposure,
            source,
            face,
            zone,
        },
        ZoneProgress::Complete(draft) => {
            let actor = parent.object.controller;
            if !unspent(state, exposure, source) || !playable_land(state, actor, source) {
                return Err(invalid_state(
                    "Runestone land no longer has its own-turn quota",
                ));
            }
            let quota_before = u32::from(state.player(actor)?.land_plays_remaining);
            host.clear_mana_reversibility(state, actor)?;
            let [arrival] = commit_moves(host, state, catalog, draft, &[source])?
                .try_into()
                .map_err(|_| invalid_state("Runestone land lost its exact arrival"))?;
            if arrival.destination == Zone::Battlefield && host.face_state(state, arrival.object).ok() != Some(face) {
                return Err(invalid_state("Runestone land arrived on a face that was not declared"));
            }
            host.spend_land_play(state, actor)?;
            let quota_after = u32::from(state.player(actor)?.land_plays_remaining);
            if quota_before.checked_sub(1) != Some(quota_after) {
                return Err(invalid_state(
                    "Runestone land did not consume exactly one quota",
                ));
            }
            let at = host.emit_caused_event(
                state,
                arrival.event,
                EventKind::LandPlayed {
                    seat: actor,
                    land: arrival.object,
                },
            )?;
            host.emit_caused_event(
                state,
                at,
                EventKind::Scheduler(SchedulerEvent::RunestoneLandPlayed {
                    exposure,
                    source,
                    parent: parent.id,
                    face,
                    quota_before,
                    quota_after,
                }),
            )?;
            Phase::Play { exposure }
        }
    };
    issue(
        host,
        state,
        catalog,
        Window {
            parent: parent.id,
            announcement,
            phase,
        },
    )
}

pub fn pending_parent(state: &State, exposure: EventId, parent: StackId) -> bool {
    state.scheduler.pending.as_ref().is_some_and(|pending| {
        matches!(&pending.kind, PendingKind::Runestone(window) if window.parent == parent
            && matches!(&window.phase, Phase::Play{exposure: actual} | Phase::Land{exposure: actual,..}
                         if *actual==exposure))
    })
}

pub fn sealed_close(
    state: &State,
    parent: StackId,
    exposure: EventId,
    after: EventId,
) -> Option<EventId> {
    let mut rows = events::events_after(state, after).iter().filter(|event| {
        event.cause == Some(exposure)
            && matches!(&event.kind, EventKind::Scheduler(SchedulerEvent::RunestoneClosed {
                parent: actual
            }) if *actual == parent)
    });
    let row = rows.next()?;
    rows.next().is_none().then_some(row.id)
}

pub fn validate_history(
    host: &dyn SchedulerFlowsHost,state: &State, catalog: &Catalog) -> Result<(), Error> {
    use std::collections::BTreeSet;
    let mut lands = BTreeSet::new();
    let mut closed = BTreeSet::new();
    let invalid = || invalid_state("Malformed historical Runestone continuation");
    for row in events::journal(state) {
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::RunestoneLandPlayed {
                exposure,
                source,
                parent,
                face: played_face,
                quota_before,
                quota_after,
            }) => {
                let exposure_row = events::event_at(state, *exposure).ok_or_else(invalid)?;
                let announcement = exposure_row.cause.ok_or_else(invalid)?;
                let (actor, _, _) = room_announcement(host, state, catalog, *parent, announcement)?;
                let domain = exposed(host, state, catalog, *parent, announcement, *exposure)?;
                let Some(face) = domain.iter().find(|face| face.object == *source) else {
                    return Err(invalid());
                };
                let card = catalog.card(&face.definition).ok_or_else(invalid)?;
                let at = row
                    .cause
                    .and_then(|id| events::event_at(state, id))
                    .ok_or_else(invalid)?;
                let EventKind::LandPlayed { seat, land } = &at.kind else {
                    return Err(invalid());
                };
                let departure = events::departure(state, *source).ok_or_else(invalid)?;
                let moved = at
                    .cause
                    .and_then(|id| events::event_at(state, id))
                    .ok_or_else(invalid)?;
                let timing = events::event_time(state, row.id).ok_or_else(invalid)?;
                if !lands.insert((*exposure, *source))
                    || closed.contains(exposure)
                    || child_cast::spent_runestone_source(state, *exposure, *source)
                    || !permitted_land_faces(card).contains(played_face)
                    || *seat != actor || timing.active_player != Some(actor)
                    || quota_before.checked_sub(1) != Some(*quota_after)
                    || events::event_time(state, at.id) != Some(timing)
                    || events::event_time(state, moved.id) != Some(timing)
                    || !(*exposure < moved.id && moved.id < at.id && at.id < row.id)
                    || departure.event != moved.id || departure.arrival != *land
                    || departure.before.object != *source || departure.before.origin != Zone::Exile
                    || departure.before.owner != actor || departure.before.definition != face.definition
                    || !(moved.cause == Some(*exposure)
                        || moved.cause.and_then(|id|events::event_at(state,id)).is_some_and(|payment| {
                            payment.cause == Some(*exposure)
                                && matches!(&payment.kind, EventKind::EntryLifePaid {seat,..} if *seat==actor)
                        }))
                    || !matches!(&moved.kind, EventKind::ZoneChanged {
                        origin: Zone::Exile, destination, ..
                    } if *destination == departure.destination)
                {
                    return Err(invalid());
                }
            }
            EventKind::Scheduler(SchedulerEvent::RunestoneClosed { parent }) => {
                let exposure = row.cause.ok_or_else(invalid)?;
                let announcement = events::event_at(state, exposure)
                    .and_then(|event| event.cause)
                    .ok_or_else(invalid)?;
                let (actor, source, _) = room_announcement(host, state, catalog, *parent, announcement)?;
                exposed(host, state, catalog, *parent, announcement, exposure)?;
                let resolved = events::events_after(state, row.id).iter()
                    .take_while(|event| events::event_time(state, event.id) == events::event_time(state,row.id))
                    .filter(|event| matches!(&event.kind,
                        EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion })
                            if conclusion.stack == *parent && conclusion.announcement == Some(announcement)
                                && conclusion.controller == actor && conclusion.source == Some(source)
                                && event.cause.is_some_and(|id| id > row.id
                                    && matches!(events::event_at(state,id).map(|e|&e.kind),
                                        Some(EventKind::Scheduler(SchedulerEvent::StackResolved { stack })) if stack==parent))))
                    .count();
                if !closed.insert(exposure) || exposure >= row.id || resolved != 1 {
                    return Err(invalid());
                }
            }
            _ => {}
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    #[test]
    fn runestone_land_play_needs_its_own_turn_and_unspent_quota() {
        assert!(land_window_open(SeatId(1), SeatId(1), 1));
        assert!(land_window_open(SeatId(1), SeatId(1), 2));
        assert!(!land_window_open(SeatId(0), SeatId(1), 2));
        assert!(!land_window_open(SeatId(1), SeatId(1), 0));
    }

    #[test]
    fn runestone_cohort_is_at_most_two_distinct_incarnations() {
        assert!(has_distinct_domain::<u32>(&[]));
        assert!(has_distinct_domain(&[1, 2]));
        assert!(!has_distinct_domain(&[1, 1]));
        assert!(!has_distinct_domain(&[1, 2, 3]));
    }
}
