//! Physical registration data records and scope helpers.

use np_card_program::artifacts::{
    AbilityKind, CardDefinition, CommanderPermission, RegisteredDeck, RegisteredDeckEntry,
    RegistrationScope,
};
use np_card_program::vocabulary::GameFormat;
use np_game_types::identity::{CardId, SeatId};
use serde::{Deserialize, Serialize};

use crate::core::StateError;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RegisteredSeatSetup {
    pub label: String,
    pub registration_id: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OrderedSeatSetup {
    pub label: String,
    pub entries: Vec<RegisteredDeckEntry>,
}

/// Position of one immutable physical copy in its original seat's registration.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RegisteredCopy {
    pub slot: u16,
    pub copy: u16,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MatchRegistration {
    pub seats: Vec<String>,
}

pub struct OpeningCard {
    pub definition: CardId,
    pub commander: bool,
    pub registered_copy: Option<RegisteredCopy>,
}

pub fn has_saga_subtype(card: &CardDefinition) -> bool {
    card.subtypes
        .iter()
        .any(|subtype| subtype.eq_ignore_ascii_case("saga"))
}

pub fn collect_commander_permissions<'a>(
    card: &'a CardDefinition,
    out: &mut Vec<&'a CommanderPermission>,
) {
    for ability in &card.abilities {
        if let AbilityKind::CommanderPermission { permission } = &ability.kind {
            out.push(permission);
        }
    }
}

pub fn registration_scope(format: GameFormat) -> Result<RegistrationScope, StateError> {
    match format {
        GameFormat::Commander => Ok(RegistrationScope::Commander),
        GameFormat::Constructed => Ok(RegistrationScope::ConstructedPrivate),
        GameFormat::Traditional => Err(StateError::Unsupported(
            "this game format has no native setup and turn contract",
        )),
    }
}

pub fn lookup_registered_entry(
    deck: &RegisteredDeck,
    copy: RegisteredCopy,
) -> Option<&RegisteredDeckEntry> {
    deck.entries
        .get(usize::from(copy.slot))
        .filter(|entry| entry.slot == copy.slot && copy.copy < entry.quantity)
}

pub fn check_scope(registration: &RegisteredDeck, format: GameFormat) -> Result<(), StateError> {
    let expected = registration_scope(format)?;
    if registration.scope != expected {
        return Err(StateError::InvalidSetup(
            "registered deck scope differs from the actual format",
        ));
    }
    Ok(())
}

/// Validate that a seat index is within `0..player_count`.
pub fn valid_seat_index(seat: SeatId, player_count: usize) -> bool {
    usize::from(seat.0) < player_count
}
