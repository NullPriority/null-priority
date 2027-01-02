//! Public hand disclosure and exact historical characteristics for a paid reveal.
#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{EventId, EventKind, EventsCoreHost, ExileFace, emit_caused, event_at};
use np_card_program::artifacts::cost::CostSlotId;
use np_rules_state_data::artifacts::cost::{PaidCostReceipt, PaidObjectCost};
use np_card_program::artifacts::CardType;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, ErrorCode};

pub struct RevealedCreature {
    pub power: Option<i32>,
    pub mana_value: u32,
}

fn invalid() -> Error {
    Error::new(
        ErrorCode::InvalidState,
        "Creature reveal does not match the committed cast payment",
    )
}

pub fn commit(
    host: &dyn EventsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    owner: SeatId,
    source: ObjectRef,
    ability: &str,
    slot: CostSlotId,
    object: ObjectRef,
    require_colorless: bool,
) -> Result<EventId, Error> {
    let card = state.object(object)?;
    if card.zone != Zone::Hand
        || card.owner != owner
        || card.face_down
        || card.physical.is_none()
        || !card.known_to.contains(&owner)
        || source.id == object.id
    {
        return Err(invalid());
    }
    let definition = card.definition.clone();
    let facts = host
        .current_characteristics(state, catalog, object)?
        .ok_or_else(invalid)?;
    let colorless = facts.colors.is_empty();
    if !facts.has_type(CardType::Creature) || (require_colorless && !colorless) {
        return Err(invalid());
    }
    let mana_value = facts.mana_value.ok_or_else(invalid)?;
    let disclosure = host.publish_hand_disclosure(
        state,
        None,
        EventKind::HandRevealed {
            owner,
            contents: vec![ExileFace { object, definition }],
        },
    )?;
    Ok(emit_caused(
        state,
        disclosure,
        EventKind::CastCreatureRevealPaid {
            owner,
            source,
            ability: ability.to_owned(),
            slot,
            object,
            colorless,
            power: facts.power,
            mana_value,
        },
    )?)
}

pub fn verify(
    state: &State,
    paid: &PaidCostReceipt,
    choice: PaidObjectCost,
    require_colorless: bool,
) -> Result<RevealedCreature, Error> {
    let row = event_at(state, choice.departure_event).ok_or_else(invalid)?;
    let EventKind::CastCreatureRevealPaid {
        owner,
        source,
        ability,
        slot,
        object,
        colorless,
        power,
        mana_value,
    } = &row.kind
    else {
        return Err(invalid());
    };
    let disclosure = row.cause.and_then(|event| event_at(state, event));
    if choice.tap_paid
        || choice.occurrence != 0
        || *owner != paid.payer
        || *source != paid.announced_source
        || ability != &paid.ability
        || *slot != choice.slot
        || *object != choice.object
        || source.id == object.id
        || (require_colorless && !*colorless)
        || !matches!(disclosure.map(|row| &row.kind),
            Some(EventKind::HandRevealed { owner: viewer, contents })
                if viewer == owner && matches!(contents.as_slice(), [card] if card.object == *object))
    {
        return Err(invalid());
    }
    Ok(RevealedCreature {
        power: *power,
        mana_value: *mana_value,
    })
}
