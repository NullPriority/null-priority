//! Hand special actions pay now and commit the corresponding exile designation.

use super::funding::FundingGroup;
use super::{
    ActionOutcome, Card, CardDefinition, Catalog, Error, Offer, PaymentQuote, Player,
    PriorityContext, Selection, SpendScope, State, Zone, activation, add_offer, definition,
    funding, live_player, reject, spell_payment,
};
use crate::game::artifacts::ManaCost;
use crate::game::events::{self, Event, EventId, EventKind};
use crate::game::scheduler::{Step, suspend};
use crate::game::state::{ExileDesignationKind, ObjectRef, SeatId, StateError};
use crate::game::wire::{Action, ExileForLaterKind};

const FORETELL_PRICE: ManaCost = ManaCost {
    generic: 2,
    colored: [0; 6],
};

trait ExileForLaterKindExt {
    fn designation(self) -> ExileDesignationKind;
    fn price(self, printed: &CardDefinition) -> Option<ManaCost>;
    fn timing(
        self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        context: PriorityContext,
    ) -> Result<bool, Error>;
}

impl ExileForLaterKindExt for ExileForLaterKind {
    fn designation(self) -> ExileDesignationKind {
        match self {
            ExileForLaterKind::Foretell => ExileDesignationKind::Foretell,
            ExileForLaterKind::Plot => ExileDesignationKind::Plot,
            ExileForLaterKind::Suspend => ExileDesignationKind::Suspend,
        }
    }

    fn price(self, printed: &CardDefinition) -> Option<ManaCost> {
        let mut costs =
            printed
                .abilities
                .iter()
                .filter_map(|ability| match (&ability.kind, self) {
                    (
                        super::AbilityKind::CastPermission {
                            permission: super::CastPermission::Foretell { .. },
                        },
                        ExileForLaterKind::Foretell,
                    ) => Some(FORETELL_PRICE),
                    (
                        super::AbilityKind::CastPermission {
                            permission: super::CastPermission::Plot { mana },
                        },
                        ExileForLaterKind::Plot,
                    ) => Some(*mana),
                    (
                        super::AbilityKind::CastPermission {
                            permission:
                                super::CastPermission::Suspend {
                                    mana,
                                    time_counters,
                                },
                        },
                        ExileForLaterKind::Suspend,
                    ) if *time_counters > 0 => Some(*mana),
                    _ => None,
                });
        let price = costs.next()?;
        costs.next().is_none().then_some(price)
    }

    fn timing(
        self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        context: PriorityContext,
    ) -> Result<bool, Error> {
        match self {
            ExileForLaterKind::Foretell => Ok(context.is_active_player),
            ExileForLaterKind::Plot => Ok(context.sorcery_timing()),
            ExileForLaterKind::Suspend => suspend::hand_timing(catalog, state, actor, source),
        }
    }
}

fn eligible_price(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &CardDefinition,
    designation: ExileForLaterKind,
) -> Result<Option<super::Price>, Error> {
    if catalog.schema_version() < 6
        || !events::has_event_time(state)
        || state.turn_sequence() == 0
        || card.zone != Zone::Hand
        || card.owner != player.id
        || card.face_down
        || card.physical.is_none()
        || printed.secondary_face.is_some()
        || !designation.timing(state, catalog, player.id, card.reference(), context)?
    {
        return Ok(None);
    }
    Ok(designation
        .price(printed)
        .map(|mana| super::Price::new(&mana, 0)))
}

pub(super) fn add_offers(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &CardDefinition,
    funds: &[FundingGroup],
    offers: &mut Vec<Offer>,
) -> Result<(), Error> {
    for designation in [
        ExileForLaterKind::Foretell,
        ExileForLaterKind::Plot,
        ExileForLaterKind::Suspend,
    ] {
        let Some(price) =
            eligible_price(state, catalog, player, context, card, printed, designation)?
        else {
            continue;
        };
        let window = spell_payment(state, player, catalog, price, SpendScope::Other, funds)?;
        if window.payable() {
            add_offer(
                offers,
                Action::ExileForLater {
                    source: card.reference(),
                    designation,
                },
                window.slots()?,
            )?;
        }
    }
    Ok(())
}

fn current_price(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    source: ObjectRef,
    designation: ExileForLaterKind,
) -> Result<super::Price, Error> {
    let card = state
        .object(source)
        .map_err(|_| reject("Special-action source is stale"))?;
    let printed = definition(catalog, card)?;
    eligible_price(state, catalog, player, context, card, printed, designation)?
        .ok_or_else(|| reject("The hand special action is no longer legal"))
}

pub(super) fn quote(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    source: ObjectRef,
    designation: ExileForLaterKind,
    offer: &Offer,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let price = current_price(state, catalog, player, context, source, designation)?;
    let funds = funding::discover(state, catalog, player)?;
    spell_payment(state, player, catalog, price, SpendScope::Other, &funds)?.quote(
        prefix,
        &offer.choices,
        Vec::new(),
        true,
    )
}

pub(super) fn commit(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    designation: ExileForLaterKind,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let player = live_player(state, actor)?;
    let price = current_price(state, catalog, player, context, source, designation)?;
    let funds = funding::discover(state, catalog, player)?;
    let plan =
        spell_payment(state, player, catalog, price, SpendScope::Other, &funds)?.plan(selection)?;
    state.clear_mana_reversibility(actor)?;
    let payment = activation::commit_payment_with_receipt(state, catalog, actor, plan)?;
    let arrival = events::commit_hand_special_exile(
        state,
        catalog,
        actor,
        source,
        designation.designation(),
    )?;
    let event = events::publish_hand_exile_action(
        state,
        arrival.event,
        EventKind::HandExileSpecialAction {
            seat: actor,
            action: designation,
            spent: payment.amounts,
            spent_sources: payment.sources,
        },
    )?;
    let printed = definition(catalog, state.object(arrival.object)?)?;
    if events::event_at(state, event)
        .and_then(|row| receipt_turn(state, arrival.object, actor, designation, printed, row))
        != Some(state.turn_sequence())
    {
        return Err(Error::new(
            crate::game::wire::ErrorCode::InvalidState,
            "Special action lost its committed payment or exile receipt",
        ));
    }
    state.record_hand_special_exile_action(actor, arrival.object, event)?;
    if designation == ExileForLaterKind::Suspend {
        suspend::finish_exile(catalog, state, actor, arrival.object, event)?;
    }
    Ok(ActionOutcome {
        wards: Vec::new(),
        stack: None,
        provisional_cast: None,
        events: Vec::new(),
        paid_cost: None,
        pending_land: None,
        note: None,
    })
}

fn receipt_turn(
    state: &State,
    exile: ObjectRef,
    actor: SeatId,
    action: ExileForLaterKind,
    printed: &CardDefinition,
    row: &Event,
) -> Option<u64> {
    let EventKind::HandExileSpecialAction {
        seat,
        action: recorded,
        spent,
        ..
    } = &row.kind
    else {
        return None;
    };
    let price = action.price(printed)?;
    if *seat != actor
        || *recorded != action
        || spent.iter().copied().map(u64::from).sum::<u64>()
            != u64::from(price.generic) + price.colored.iter().copied().map(u64::from).sum::<u64>()
        || spent
            .iter()
            .zip(price.colored)
            .any(|(&actual, required)| actual < u32::from(required))
    {
        return None;
    }
    let hand = ObjectRef {
        id: exile.id,
        incarnation: exile.incarnation.checked_sub(1)?,
    };
    let departure = events::departure(state, hand)?;
    if Some(departure.event) != row.cause
        || departure.before.owner != actor
        || departure.before.origin != Zone::Hand
        || departure.before.definition != printed.id
        || departure.destination != Zone::Exile
        || departure.arrival != exile
    {
        return None;
    }
    let time = events::event_time(state, row.id)?;
    let movement_time = events::event_time(state, departure.event)?;
    if time != movement_time
        || (action != ExileForLaterKind::Suspend && time.active_player != Some(actor))
        || (action == ExileForLaterKind::Plot
            && !matches!(time.step, Step::PrecombatMain | Step::PostcombatMain))
    {
        return None;
    }
    match events::event_at(state, departure.event)?.kind {
        EventKind::ZoneChanged { from: None, to, .. }
            if to == (action != ExileForLaterKind::Foretell).then_some(exile) =>
        {
            Some(time.turn_sequence)
        }
        _ => None,
    }
}

pub(crate) fn validate_hand_special_exiles(
    state: &State,
    catalog: &Catalog,
) -> Result<(), StateError> {
    let invalid =
        || StateError::InvalidSnapshot("special-action exile lost its exact committed receipt");
    for designation in state.hand_special_exile_actions() {
        let action = match designation.kind {
            ExileDesignationKind::Foretell => ExileForLaterKind::Foretell,
            ExileDesignationKind::Plot => ExileForLaterKind::Plot,
            ExileDesignationKind::Suspend => ExileForLaterKind::Suspend,
            _ => return Err(invalid()),
        };
        let card = state.object(designation.object)?;
        let printed = catalog.card(&card.definition).ok_or_else(invalid)?;
        let event = designation
            .action_event
            .and_then(|event| events::event_at(state, event))
            .ok_or_else(invalid)?;
        if receipt_turn(
            state,
            designation.object,
            designation.actor,
            action,
            printed,
            event,
        ) != Some(designation.issued_turn)
            || (action == ExileForLaterKind::Suspend
                && (!validate_suspend_action(
                    state,
                    catalog,
                    designation.object,
                    designation.actor,
                    &printed.id,
                    event.id,
                    events::tail(state),
                ) || !suspend::valid_live_count(state, designation.object)))
            || (action == ExileForLaterKind::Foretell
                && (card.known_to.len() != 1
                    || !card.known_to.contains(&designation.actor)
                    || !card.revealed_to.is_empty()))
        {
            return Err(invalid());
        }
    }
    Ok(())
}

pub(crate) fn validate_suspend_action(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    actor: SeatId,
    definition: &str,
    action: EventId,
    through: EventId,
) -> bool {
    let Some(printed) = catalog.card(definition) else {
        return false;
    };
    let Some(permission) = suspend::permission(catalog, definition) else {
        return false;
    };
    let super::AbilityKind::CastPermission { permission } = &permission.kind else {
        return false;
    };
    let Some(initial) = permission.suspend_time_counters() else {
        return false;
    };
    let Some(row) = events::event_at(state, action) else {
        return false;
    };
    let Some(action_time) = events::event_time(state, action) else {
        return false;
    };
    if action >= through
        || receipt_turn(
            state,
            source,
            actor,
            ExileForLaterKind::Suspend,
            printed,
            row,
        )
        .is_none()
    {
        return false;
    }
    let mut placements = events::events_after(state, action)
        .iter()
        .take_while(|event| event.id <= through)
        .filter(|event| event.cause == Some(action)
            && events::event_time(state, event.id) == Some(action_time)
            && matches!(&event.kind,
            EventKind::CounterPlaced { subject, counter, amount, actor: Some(placed), .. }
                if *subject == source && counter == "time" && *amount == u32::from(initial) && *placed == actor));
    placements.next().is_some() && placements.next().is_none()
}

pub(super) fn validate_later_cast(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
    announcement: Option<EventId>,
    printed: &CardDefinition,
    action: ExileForLaterKind,
) -> bool {
    let Some(announcement) = announcement else {
        return false;
    };
    let Some(time) = events::event_time(state, announcement) else {
        return false;
    };
    let Some(incarnation) = source.incarnation.checked_sub(1) else {
        return false;
    };
    let exile = ObjectRef {
        id: source.id,
        incarnation,
    };
    let Some(hand_incarnation) = incarnation.checked_sub(1) else {
        return false;
    };
    let hand = ObjectRef {
        id: source.id,
        incarnation: hand_incarnation,
    };
    let Some(departure) = events::departure(state, hand) else {
        return false;
    };
    if action == ExileForLaterKind::Plot
        && (time.active_player != Some(actor)
            || !matches!(time.step, Step::PrecombatMain | Step::PostcombatMain))
    {
        return false;
    }
    events::journal(state).iter().any(|row| {
        row.cause == Some(departure.event)
            && row.id < announcement
            && receipt_turn(state, exile, actor, action, printed, row)
                .is_some_and(|issue_turn| issue_turn < time.turn_sequence)
    })
}
