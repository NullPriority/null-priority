//! Hand special actions pay now and commit the corresponding exile designation.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::funding::FundingGroup;
use super::{
    ActionOutcome, ActionsCastingHost, Card, CardDefinition, Catalog, Error, Offer, PaymentQuote,
    Player, PriorityContext, Selection, SpendScope, State, Zone, add_offer, definition,
    live_player, reject,
};
use crate::game::artifacts::ManaCost;
use crate::game::events::{self, Event, EventId, EventKind};
use crate::game::scheduler::Step;
use crate::game::state::{ExileDesignationKind, ObjectRef, SeatId, StateError};
use crate::game::wire::{Action, ExileForLaterKind};
use crate::host::PaymentWindow;

fn spell_payment<'a>(
    host: &'a dyn ActionsCastingHost,
    state: &'a State,
    player: &'a Player,
    catalog: &'a Catalog,
    price: super::Price,
    scope: SpendScope,
    sources: &'a [FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    PaymentWindow::for_player(
        host,
        state,
        player,
        catalog,
        scope,
        price,
        sources,
        None,
        catalog.schema_version() == 1,
    )
}

const FORETELL_PRICE: ManaCost = ManaCost {
    generic: 2,
    colored: [0; 6],
};

trait ExileForLaterKindExt: Sized {
    fn designation(self) -> ExileDesignationKind;
    fn price(self, printed: &CardDefinition) -> Option<ManaCost>;
    fn timing(
        self,
        host: &dyn ActionsCastingHost,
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
        host: &dyn ActionsCastingHost,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        context: PriorityContext,
    ) -> Result<bool, Error> {
        match self {
            ExileForLaterKind::Foretell => Ok(context.is_active_player),
            ExileForLaterKind::Plot => Ok(context.sorcery_timing()),
            ExileForLaterKind::Suspend => host.suspend_hand_timing(catalog, state, actor, source),
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn eligible_price(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &CardDefinition,
    designation: ExileForLaterKind,
) -> Result<Option<super::Price>, Error> {
    if catalog.schema_version() < 6
        || !host.has_event_time(state)
        || state.turn_sequence() == 0
        || card.zone != Zone::Hand
        || card.owner != player.id
        || card.face_down
        || card.physical.is_none()
        || printed.secondary_face.is_some()
        || !designation.timing(host, state, catalog, player.id, card.reference(), context)?
    {
        return Ok(None);
    }
    Ok(designation
        .price(printed)
        .map(|mana| super::Price::new(&mana, 0)))
}

#[allow(clippy::too_many_arguments)]
pub fn add_offers(
    host: &dyn ActionsCastingHost,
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
            eligible_price(host, state, catalog, player, context, card, printed, designation)?
        else {
            continue;
        };
        let window = spell_payment(host, state, player, catalog, price, SpendScope::Other, funds)?;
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
    host: &dyn ActionsCastingHost,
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
    eligible_price(host, state, catalog, player, context, card, printed, designation)?
        .ok_or_else(|| reject("The hand special action is no longer legal"))
}

#[allow(clippy::too_many_arguments)]
pub fn quote(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    source: ObjectRef,
    designation: ExileForLaterKind,
    offer: &Offer,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let price = current_price(host, state, catalog, player, context, source, designation)?;
    let funds = host.discover_funding(state, catalog, player)?;
    spell_payment(host, state, player, catalog, price, SpendScope::Other, &funds)?.quote(
        prefix,
        &offer.choices,
        Vec::new(),
        true,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn commit(
    host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    designation: ExileForLaterKind,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let (plan, price_ok) = {
        let player = live_player(state, actor)?;
        let price = current_price(host, state, catalog, player, context, source, designation)?;
        let funds = host.discover_funding(state, catalog, player)?;
        let plan = spell_payment(host, state, player, catalog, price, SpendScope::Other, &funds)?
            .plan(selection)?;
        (plan, true)
    };
    let _ = price_ok;
    host.clear_mana_reversibility(state, actor)?;
    let payment = host.commit_payment_with_receipt(state, catalog, actor, plan)?;
    let arrival = host.commit_hand_special_exile(
        state,
        catalog,
        actor,
        source,
        designation.designation(),
    )?;
    let event = host.publish_hand_exile_action(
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
        .and_then(|row| receipt_turn(host, state, arrival.object, actor, designation, printed, row))
        != Some(state.turn_sequence())
    {
        return Err(Error::new(
            crate::game::wire::ErrorCode::InvalidState,
            "Special action lost its committed payment or exile receipt",
        ));
    }
    host.record_hand_special_exile_action(state, actor, arrival.object, event)?;
    if designation == ExileForLaterKind::Suspend {
        host.suspend_finish_exile(catalog, state, actor, arrival.object, event)?;
    }
    Ok(ActionOutcome::empty())
}

fn receipt_turn(
    host: &dyn ActionsCastingHost,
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
    let time = host.event_time(state, row.id)?;
    let movement_time = host.event_time(state, departure.event)?;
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

pub fn validate_hand_special_exiles(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
) -> Result<(), StateError> {
    let invalid =
        || StateError::InvalidSnapshot("special-action exile lost its exact committed receipt");
    for designation in state.play_permissions.exile_designations.values().filter(|row| {
        row.action_event.is_some()
            || matches!(row.kind, ExileDesignationKind::Foretell | ExileDesignationKind::Plot)
    }) {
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
            host,
            state,
            designation.object,
            designation.actor,
            action,
            printed,
            event,
        ) != Some(designation.issued_turn)
            || (action == ExileForLaterKind::Suspend
                && (!validate_suspend_action(
                    host,
                    state,
                    catalog,
                    designation.object,
                    designation.actor,
                    &printed.id,
                    event.id,
                    events::tail(state),
                ) || !host.suspend_valid_live_count(state, designation.object)))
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

#[allow(clippy::too_many_arguments)]
pub fn validate_suspend_action(
    host: &dyn ActionsCastingHost,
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
    let Some(permission) = printed.abilities.iter().find(|ability| {
        matches!(
            &ability.kind,
            super::AbilityKind::CastPermission {
                permission: super::CastPermission::Suspend { .. }
            }
        )
    }) else {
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
    let Some(action_time) = host.event_time(state, action) else {
        return false;
    };
    if action >= through
        || receipt_turn(
            host,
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
            && host.event_time(state, event.id) == Some(action_time)
            && matches!(&event.kind,
            EventKind::CounterPlaced { subject, counter, amount, actor: Some(placed), .. }
                if *subject == source && counter == "time" && *amount == u32::from(initial) && *placed == actor));
    placements.next().is_some() && placements.next().is_none()
}

pub fn validate_later_cast(
    host: &dyn ActionsCastingHost,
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
    let Some(time) = host.event_time(state, announcement) else {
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
            && receipt_turn(host, state, exile, actor, action, printed, row)
                .is_some_and(|issue_turn| issue_turn < time.turn_sequence)
    })
}
