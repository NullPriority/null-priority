//! Static cast payment scopes, actual selected costs, and replay validation.
use std::collections::BTreeSet;

use crate::game::artifacts::cost::{CostPaymentModifier, CostSpec, PaidObjectCost};
use crate::game::artifacts::static_payment::{StaticCastPayment, StaticCastPaymentSource};
use crate::game::artifacts::{AbilityKind, CardType, CastMethod, Catalog, ManaColor};
use crate::game::events::{self, EventError, EventId, EventKind, PaidDepartureKind};
use crate::game::layers::{self, CastingSubject, CharacteristicRead};
use crate::game::state::{Card, FaceState, ObjectRef, SeatId, State, Zone};
use crate::game::wire::Error;

pub(crate) fn active_grants(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    card: &Card,
    face: FaceState,
    method: CastMethod,
) -> Result<Vec<StaticCastPaymentSource>, Error> {
    if catalog.schema_version() < 6 {
        return Ok(Vec::new());
    }
    let frame = CharacteristicRead::new(state, catalog);
    let mut grants = Vec::new();
    for source in state
        .battlefield()
        .filter(|source| source.controller == actor && !source.phased_out)
    {
        let Some(active) = layers::active_source_abilities(&frame, source.reference())? else {
            continue;
        };
        for ability in active.programs {
            if let AbilityKind::StaticCastPaymentGrant { grant } = ability.kind
                && layers::component_ability_active(
                    state,
                    source,
                    active.registry_owner,
                    &ability.id,
                )
            {
                grants.push(StaticCastPaymentSource {
                    source: source.reference(),
                    ability: ability.id.clone(),
                    grant,
                });
            }
        }
    }
    if grants.is_empty() {
        return Ok(grants);
    }
    let subject = CastingSubject {
        source: card.reference(),
        actor,
        origin: card.zone,
    };
    let facts = if method == CastMethod::Disguise {
        layers::prospective_disguise_facts(state, catalog, subject)?
    } else {
        layers::casting_characteristics_for_method(
            state,
            catalog,
            subject,
            face,
            method == CastMethod::Bestow,
        )?
    };
    grants.retain(|evidence| evidence.grant.applies(card.zone, &facts.types));
    grants.sort_by(|a, b| (a.source, &a.ability).cmp(&(b.source, &b.ability)));
    Ok(grants)
}

pub(crate) fn record_paid(
    state: &mut State,
    actor: SeatId,
    spell: ObjectRef,
    ability: &str,
    arrival: EventId,
    authority: &[StaticCastPaymentSource],
    authored: Option<&CostSpec>,
    paid: &[PaidObjectCost],
    convoke: &[(ObjectRef, Option<ManaColor>)],
) -> Result<(), Error> {
    let conventional = super::spell_grants::payment_modifiers(state, actor, authored);
    let mut payments = Vec::new();
    for leg in paid {
        let convoke_leg = convoke.iter().find(|(object, _)| *object == leg.object);
        let modifier = if !leg.tap_paid {
            CostPaymentModifier::Delve
        } else if convoke_leg.is_some() {
            CostPaymentModifier::Convoke
        } else {
            CostPaymentModifier::Improvise
        };
        if conventional.contains(&modifier) {
            continue;
        }
        let source = authority
            .iter()
            .find(|evidence| evidence.grant.modifier() == modifier)
            .ok_or_else(|| super::invalid_state("static payment lost its grant owner"))?;
        payments.push(StaticCastPayment {
            authority: source.clone(),
            paid: leg.clone(),
            color: convoke_leg.and_then(|(_, color)| *color),
        });
    }
    if !payments.is_empty() {
        events::emit_caused(
            state,
            arrival,
            EventKind::StaticCastPaymentCommitted {
                spell,
                actor,
                ability: ability.into(),
                payments,
            },
        )?;
    }
    Ok(())
}

/// The controller at the retained occurrence, even if the grant source later changes zones.
pub(crate) fn controller_at_payment(state: &State, at: EventId, source: ObjectRef) -> Option<SeatId> {
    for event in events::journal(state).iter().filter(|event| event.id >= at) {
        match &event.kind {
            EventKind::ControlChanged {
                permanent,
                previous,
                ..
            } if *permanent == source => return Some(*previous),
            EventKind::ZoneChanged {
                from: Some(previous),
                origin: Zone::Battlefield,
                details: Some(details),
                ..
            } if *previous == source => return details.departing_controller(),
            _ => {}
        }
    }
    state
        .object(source)
        .ok()
        .filter(|card| card.zone == Zone::Battlefield)
        .map(|card| card.controller)
}

fn was_printed_cast_grant_face(
    state: &State, at: EventId, source: ObjectRef, printed: &crate::game::artifacts::CardDefinition,
    ability: &str,
) -> bool {
    if printed.layout != crate::game::artifacts::CardLayout::Transform {
        return true;
    }
    let Some(secondary) = printed.secondary_face.as_ref() else { return false; };
    let face_name = events::journal(state).iter().rev().filter(|event| event.id <= at).find_map(|event|
        match &event.kind {
            EventKind::PermanentTransformed { after, .. } if after.reference == source =>
                Some(after.name.as_str()),
            EventKind::ZoneChanged { to: Some(arrived), destination: Zone::Battlefield, entry: Some(facts), .. }
                if *arrived == source => Some(facts.name.as_str()),
            _ => None,
        });
    let back_grant = secondary.abilities.iter().any(|program| program.id == ability);
    match face_name {
        Some(name) if name == secondary.name => back_grant,
        Some(name) => !back_grant && printed.name.split(" // ").next() == Some(name),
        // Catalog fixtures may begin on the front face without an arrival event.
        None => !back_grant,
    }
}

pub(crate) fn validate_history(state: &State, catalog: &Catalog) -> Result<(), EventError> {
    use crate::game::events::validate_selected_tap_payment;
    let bad = || {
        EventError::Invalid(
            "static spell payment differs from its committed cast, grant or paid object",
        )
    };
    let journal = events::journal(state);
    let mut seen = BTreeSet::new();
    for row in journal {
        let EventKind::StaticCastPaymentCommitted {
            spell,
            actor,
            ability,
            payments,
        } = &row.kind
        else {
            continue;
        };
        let arrival = row
            .cause
            .and_then(|id| events::event_at(state, id))
            .ok_or_else(bad)?;
        if catalog.schema_version() != 6
            || !seen.insert(*spell)
            || payments.is_empty()
            || !matches!(&arrival.kind, EventKind::ZoneChanged { to: Some(object), destination: Zone::Stack, .. }
                if object == spell)
        {
            return Err(bad());
        }
        let mut casts = journal
            .iter()
            .filter(|event| event.id > row.id)
            .filter_map(|event| match &event.kind {
                EventKind::SpellCast {
                    seat,
                    source,
                    ability: program,
                    origin,
                    facts: Some(facts),
                    ..
                } if seat == actor && source == spell && program == ability => {
                    Some((*origin, facts))
                }
                _ => None,
            });
        let (origin, facts) = casts.next().ok_or_else(bad)?;
        if casts.next().is_some() {
            return Err(bad());
        }
        let mut objects = BTreeSet::new();
        let mut paid_events = BTreeSet::new();
        for payment in payments {
            let authority = &payment.authority;
            let paid = &payment.paid;
            let parent = catalog
                .card_for_ability(&authority.ability)
                .ok_or_else(bad)?;
            if state.retained_object_definition(authority.source.id) != Some(parent.id.as_str())
                || controller_at_payment(state, arrival.id, authority.source) != Some(*actor)
                || !was_printed_cast_grant_face(state, arrival.id, authority.source, parent, &authority.ability)
                || !catalog.ability(&authority.ability).is_some_and(|ability| {
                    matches!(&ability.kind,
                    AbilityKind::StaticCastPaymentGrant { grant } if *grant == authority.grant)
                })
                || !authority.grant.applies(origin, &facts.types)
                || !objects.insert(paid.object)
                || !paid_events.insert(paid.departure_event)
                || paid.object.id == spell.id
                || !(arrival.id < paid.departure_event && paid.departure_event < row.id)
            {
                return Err(bad());
            }
            match authority.grant.modifier() {
                modifier @ (CostPaymentModifier::Convoke | CostPaymentModifier::Improvise) => {
                    validate_selected_tap_payment(
                        state,
                        paid.departure_event,
                        paid.object,
                        *actor,
                        ability,
                        paid.slot,
                        paid.occurrence,
                    )?;
                    let tap = events::event_at(state, paid.departure_event).ok_or_else(bad)?;
                    let EventKind::TapChanged { before, .. } = &tap.kind else {
                        return Err(bad());
                    };
                    let legal = match modifier {
                        CostPaymentModifier::Convoke => {
                            before.has_type(CardType::Creature)
                                && payment.color.is_none_or(|color| {
                                    color != ManaColor::Colorless && before.colors.contains(&color)
                                })
                        }
                        CostPaymentModifier::Improvise => {
                            before.has_type(CardType::Artifact) && payment.color.is_none()
                        }
                        _ => false,
                    };
                    if !paid.tap_paid
                        || paid.slot != crate::game::artifacts::cost::CostSlotId::SOURCE
                        || !legal
                    {
                        return Err(bad());
                    }
                }
                CostPaymentModifier::Delve => {
                    let departure = events::paid_selected_departure(
                        state,
                        paid.object,
                        paid.departure_event,
                        *actor,
                        ability,
                        paid.slot,
                        paid.occurrence,
                        PaidDepartureKind::Exile,
                    )?;
                    if paid.tap_paid
                        || payment.color.is_some()
                        || departure.before.origin != Zone::Graveyard
                        || departure.before.owner != *actor
                        || departure.destination != Zone::Exile
                    {
                        return Err(bad());
                    }
                }
                _ => return Err(bad()),
            }
        }
    }
    Ok(())
}
