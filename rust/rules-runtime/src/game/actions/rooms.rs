//! Sorcery-speed, non-stack payment for one locked Room door.

use super::activation::{apply_room_unlock_cost_modifiers, commit_payment};
use super::funding::{FundingGroup, discover};
use super::payment::{PaymentWindow, Price};
use super::resources::SpendScope;
use super::{ActionOutcome, PaymentQuote, PriorityContext, add_offer, live_player, reject};
use crate::game::artifacts::{Catalog, ManaCost};
use crate::game::events;
use crate::game::state::{ObjectRef, Player, RoomDoor, SeatId, State, Zone};
use crate::game::wire::{Action, Error, Offer, Selection};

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
    state: &State,
    catalog: &Catalog,
    player: &Player,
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

pub(super) fn append_offers(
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
                let mana = apply_room_unlock_cost_modifiers(state,catalog,player.id,source,base)?;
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

pub(super) fn quote(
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
    let mana = apply_room_unlock_cost_modifiers(state,catalog,player.id,source,base)?;
    let funding = discover(state, catalog, player)?;
    window(state, catalog, player, mana, &funding)?.quote(prefix, &offer.choices, Vec::new(), true)
}

pub(super) fn unlock(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    door: RoomDoor,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let base = cost(state, catalog, actor, context, source, door)
        .ok_or_else(|| reject("Room door is no longer available"))?;
    let mana = apply_room_unlock_cost_modifiers(state,catalog,actor,source,base)?;
    let player = live_player(state, actor)?;
    let funding = discover(state, catalog, player)?;
    let plan = window(state, catalog, player, mana, &funding)?.plan(selection)?;
    commit_payment(state, catalog, actor, plan)?;
    let transition = state.unlock_room_door(source, actor, door)?;
    events::publish_room_unlocked(
        state,
        catalog,
        None,
        source,
        door,
        transition.became_fully_unlocked,
    )?;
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
