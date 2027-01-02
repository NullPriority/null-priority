//! Sorcery-speed, non-stack payment for one locked Room door.

use crate::actions_root::{live_player, reject};
use crate::funding::FundingGroup;
use crate::host::{ActionsPaymentHost, PriorityContext};
use crate::payment::{PaymentQuote, PaymentWindow, Price};
use crate::resources::SpendScope;
use crate::artifacts::{Catalog, ManaCost};
use crate::state::{ObjectRef, Player, RoomDoor, SeatId, State, Zone};
use crate::wire::{Action, ChoiceSlot, Error, ErrorCode, Offer, OfferId, Selection};

fn add_offer(
    offers: &mut Vec<Offer>,
    action: Action,
    choices: Vec<ChoiceSlot>,
) -> Result<(), Error> {
    let id = u32::try_from(offers.len() + 1)
        .ok()
        .filter(|id| *id < u32::MAX)
        .ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "Priority offer ID space exhausted")
        })?;
    offers.push(Offer {
        id: OfferId(id),
        action,
        choices,
    });
    Ok(())
}

fn cost(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    door: RoomDoor,
) -> Option<ManaCost> {
    if catalog.schema_version() != 6 || !context.sorcery_timing() {
        return None;
    }
    let card = state.object(source).ok()?;
    if card.zone != Zone::Battlefield
        || card.face_down
        || card.phased_out
        || card.controller != actor
    {
        return None;
    }
    let doors = card.unlocked_doors.as_ref()?;
    if doors.is_unlocked(door) {
        return None;
    }
    // This remains a special action if the permanent loses its printed abilities.
    catalog.card(&card.definition)?.room_door_cost(door)
}

fn window<'a>(
    state: &'a State,
    catalog: &'a Catalog,
    player: &'a Player,
    mana: ManaCost,
    funding: &'a [FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    PaymentWindow::for_player(
        state,
        player,
        catalog,
        SpendScope::Other,
        Price::new(&mana, 0),
        funding,
        None,
        false,
    )
}

pub fn append_offers(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    funding: &[FundingGroup],
    offers: &mut Vec<Offer>,
) -> Result<(), Error> {
    if !context.sorcery_timing() {
        return Ok(());
    }
    for card in state.battlefield() {
        let source = card.reference();
        for door in [RoomDoor::Left, RoomDoor::Right] {
            if let Some(base) = cost(state, catalog, player.id, context, source, door) {
                let mana = host.apply_room_unlock_cost_modifiers(
                    state, catalog, player.id, source, base,
                )?;
                let payment = window(state, catalog, player, mana, funding)?;
                if payment.payable() {
                    add_offer(
                        offers,
                        Action::UnlockRoom { source, door },
                        payment.slots()?,
                    )?;
                }
            }
        }
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub fn quote(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    source: ObjectRef,
    door: RoomDoor,
    offer: &Offer,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let base = cost(state, catalog, player.id, context, source, door)
        .ok_or_else(|| reject("Room door is no longer available"))?;
    let mana = host.apply_room_unlock_cost_modifiers(state, catalog, player.id, source, base)?;
    let funding = crate::funding::discover(host, state, catalog, player)?;
    window(state, catalog, player, mana, &funding)?.quote(prefix, &offer.choices, Vec::new(), true)
}

#[allow(clippy::too_many_arguments)]
pub fn unlock(
    host: &dyn ActionsPaymentHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    door: RoomDoor,
    selection: &Selection,
) -> Result<(), Error> {
    let base = cost(state, catalog, actor, context, source, door)
        .ok_or_else(|| reject("Room door is no longer available"))?;
    let mana = host.apply_room_unlock_cost_modifiers(state, catalog, actor, source, base)?;
    let plan = {
        let player = live_player(state, actor)?;
        let funding = crate::funding::discover(host, state, catalog, player)?;
        window(state, catalog, player, mana, &funding)?.plan(selection)?
    };
    host.activation_commit_payment(state, catalog, actor, plan)?;
    let transition = host.unlock_room_door(state, source, actor, door)?;
    host.publish_room_unlocked(
        state,
        catalog,
        None,
        source,
        door,
        transition.became_fully_unlocked,
    )?;
    Ok(())
}
