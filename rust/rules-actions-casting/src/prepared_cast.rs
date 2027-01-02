//! Copy placement and saved provenance for a paid Prepared inset cast.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::artifacts::cost::{PaidCostReceipt, SpecialManaSymbol};
use crate::game::artifacts::{CastMethod, Catalog, CostSpec, ManaColor};
use crate::game::events::{self, EventId, EventKind};
use crate::game::scheduler::{SchedulerEvent, StackEntry, StackKind};
use crate::game::state::{FaceState, ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer};

const HYBRID_SLOT: &str = "prepared_hybrid";

pub fn hybrid_colors(cost: Option<&CostSpec>) -> Option<[ManaColor; 2]> {
    let mana = cost?.extended_mana.as_ref()?;
    match mana.symbols.as_slice() {
        [SpecialManaSymbol::Hybrid { left, right }] if mana.x_count == 0 && left != right => {
            Some([*left, *right])
        }
        _ => None,
    }
}

fn hybrid_value(color: ManaColor) -> ChoiceValue {
    ChoiceValue::Option {
        id: ["white", "blue", "black", "red", "green", "colorless"][color.index()].into(),
    }
}

pub fn hybrid_slot(color: ManaColor) -> ChoiceSlot {
    ChoiceSlot {
        id: HYBRID_SLOT.into(),
        min: 1,
        max: 1,
        options: vec![hybrid_value(color)],
    }
}

pub fn matches_offer(offer: &Offer, color: Option<ManaColor>) -> bool {
    let slot = offer.choices.iter().find(|slot| slot.id == HYBRID_SLOT);
    match (color, slot) {
        (None, None) => true,
        (Some(color), Some(slot)) => {
            slot.min == 1 && slot.max == 1 && slot.options == [hybrid_value(color)]
        }
        _ => false,
    }
}

fn create_inset_copy(
    host: &dyn crate::host::ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    carrier: ObjectRef,
) -> Result<ObjectRef, Error> {
    let source =
        host.create_copy_of_object(state, catalog, actor, actor, carrier, Zone::Stack, false, None)?;
    host.install_declared_back_face(state, catalog, source, Zone::Stack)?;
    Ok(source)
}

/// Only target-domain reads see this temporary projection. It has no stack
/// entry, public occurrence, or history and is never committed.
pub fn target_preview(
    host: &dyn crate::host::ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    carrier: ObjectRef,
) -> Result<(State, ObjectRef), Error> {
    let mut projected = state.clone();
    let source = create_inset_copy(host, &mut projected, catalog, actor, carrier)?;
    Ok((projected, source))
}

#[allow(clippy::too_many_arguments)]
pub fn make_stack_copy(
    host: &dyn crate::host::ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    carrier: ObjectRef,
    ability: &str,
    price_total: u64,
    hybrid: Option<ManaColor>,
    fixed: [u32; 6],
) -> Result<(ObjectRef, EventId), Error> {
    let inset = host
        .paid_prepared_inset(state, catalog, actor, carrier)
        .ok_or_else(|| Error::new(ErrorCode::IllegalAction, "Prepared carrier lost its inset"))?;
    if inset.abilities[0].id != ability || !valid_hybrid(inset.abilities[0].costs.as_ref(), hybrid)
    {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "Prepared inset ability changed",
        ));
    }
    let source = create_inset_copy(host, state, catalog, actor, carrier)?;
    let occurrence = host.emit_event(
        state,
        EventKind::Scheduler(SchedulerEvent::PreparedCopyMade {
            actor,
            carrier,
            source,
            ability: ability.to_owned(),
            price_total,
            hybrid,
            fixed,
        }),
    )?;
    Ok((source, occurrence))
}

fn valid_hybrid(cost: Option<&CostSpec>, color: Option<ManaColor>) -> bool {
    match (hybrid_colors(cost), color) {
        (None, None) => true,
        (Some(domain), Some(color)) => domain.contains(&color),
        _ => false,
    }
}

pub fn has_binding(
    host: &dyn crate::host::ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    paid: &PaidCostReceipt,
) -> bool {
    let Some(source) = entry.object.source else {
        return false;
    };
    let Some(cast) = entry
        .action_announcement
        .and_then(|id| events::event_at(state, id))
    else {
        return false;
    };
    let actor = entry.object.controller;
    let carrier = paid.announced_source;
    let Some(printed) = catalog.card(&entry.object.program.card) else {
        return false;
    };
    if entry.object.kind != StackKind::Spell
        || entry.is_copy
        || source.id == carrier.id
        || paid.payer != actor
        || paid.declaration.cast_method != CastMethod::Printed
        || paid.declaration.play_permission.is_some()
        || paid.declaration.resolution_parent.is_some()
        || paid.default_destination != Some(Zone::Graveyard)
        || !printed.paid_prepared_inset().is_some_and(|inset| {
            inset.abilities[0].id == paid.ability
                && Some(&paid.ability) == entry.object.program.ability.as_ref()
        })
        || !state.object(source).is_ok_and(|copy| {
            copy.kind == ObjectKind::Copy
                && copy.owner == actor
                && copy.controller == actor
                && copy.zone == Zone::Stack
                && copy.face_state() == FaceState::Back
                && copy.definition == printed.id
        })
        || !state.copied_token_form(source).is_some_and(|form| {
            form.definition == printed.id
                && form.source == carrier
                && form.additional_type.is_none()
                && form.exception.is_none()
        })
        || !state.card(carrier.id).is_some_and(|card| {
            card.kind == ObjectKind::Card
                && card.definition == printed.id
                && card.incarnation >= carrier.incarnation
        })
        || !matches!(&cast.kind, EventKind::SpellCast {
            origin: Zone::Battlefield, seat, source: cast_source, ability, ..
        } if *seat == actor && *cast_source == source && *ability == paid.ability)
    {
        return false;
    }
    let mut placements = events::journal(state).iter().filter(|row| {
        matches!(row.kind,
        EventKind::Scheduler(SchedulerEvent::SpellPlaced { stack, .. }) if stack == entry.id)
    });
    let Some(placement) = placements.next() else {
        return false;
    };
    let Some(creation) = placement.cause.and_then(|id| events::event_at(state, id)) else {
        return false;
    };
    placements.next().is_none()
        && events::journal(state).iter().filter(|row| matches!(row.kind,
            EventKind::Scheduler(SchedulerEvent::PreparedCopyMade { source: made, .. }) if made == source
        )).count() == 1
        && creation.id < placement.id && placement.id < cast.id
        && matches!(placement.kind, EventKind::Scheduler(SchedulerEvent::SpellPlaced {
            actor: placer, source: placed, ..
        }) if placer == actor && placed == source)
        && matches!(&creation.kind, EventKind::Scheduler(SchedulerEvent::PreparedCopyMade {
            actor: creator, carrier: original, source: made, ability, price_total, hybrid, fixed,
        }) if *creator == actor && *original == carrier && *made == source && *ability == paid.ability
            && *price_total == paid.mana_spent.into_iter().map(u64::from).sum::<u64>()
            && fixed.iter().zip(paid.mana_spent).all(|(required, spent)| spent >= *required)
            && valid_hybrid(printed.paid_prepared_inset().and_then(|inset|
                inset.abilities[0].costs.as_ref()), *hybrid))
        && host.event_time(state, creation.id).zip(host.event_time(state, cast.id))
            .is_some_and(|(made, cast)| made.revision == cast.revision)
}
