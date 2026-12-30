//! Physical registration from the exact verified Catalog and ordered copies.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{
    Catalog, FixtureCard, GameConfig, GameFormat, ObjectKind, ObjectRef, SeatId, State, StateError,
    Zone,
};
use crate::game::artifacts::{
    CapabilityProfile, CardPrinting, RegisteredDeck, RegistrationRole, RegistrationScope,
};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RegisteredMatchSetup {
    pub game_id: String,
    pub first_player: SeatId,
    pub seed: u64,
    pub config: GameConfig,
    pub players: Vec<RegisteredSeatSetup>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RegisteredSeatSetup {
    pub label: String,
    pub registration_id: String,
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
pub(super) struct MatchRegistration {
    seats: Vec<String>,
}

impl State {
    pub fn new_registered(
        catalog: &Catalog,
        setup: RegisteredMatchSetup,
    ) -> Result<Self, StateError> {
        let RegisteredMatchSetup {
            game_id,
            first_player,
            seed,
            config,
            players,
        } = setup;
        let format = config.format;
        if format == GameFormat::Constructed && players.len() != 2 {
            return Err(StateError::Unsupported(
                "registered ordinary Constructed requires two seats",
            ));
        }
        let registrations = players
            .iter()
            .map(|player| {
                let registration = catalog.registered_deck(&player.registration_id).ok_or(
                    StateError::InvalidSetup("seat registration is absent from the pinned Catalog"),
                )?;
                check_scope(registration, format)?;
                Ok(registration)
            })
            .collect::<Result<Vec<_>, StateError>>()?;
        let state_players = players
            .iter()
            .map(|player| (player.label.clone(), config.starting_life));
        let mut state = Self::empty(game_id, seed, first_player, config.clone(), state_players)?;
        state.registration = Some(MatchRegistration {
            seats: players
                .into_iter()
                .map(|player| player.registration_id)
                .collect(),
        });
        for (index, registration) in registrations.into_iter().enumerate() {
            let seat = SeatId(index as u16);
            for entry in &registration.entries {
                let commander = matches!(entry.role, RegistrationRole::Commander { .. });
                let zone = if commander {
                    Zone::Command
                } else {
                    Zone::Library
                };
                for copy in 0..entry.quantity {
                    let object = state.insert_card(
                        FixtureCard {
                            definition: entry.card.clone(),
                            owner: seat,
                            controller: seat,
                            zone,
                            commander,
                            tapped: false,
                        },
                        ObjectKind::Card,
                    )?;
                    state.object_mut(object)?.registered_copy = Some(RegisteredCopy {
                        slot: entry.slot,
                        copy,
                    });
                }
            }
            state.shuffle_opening(seat)?;
        }
        state.validate(catalog)?;
        Ok(state)
    }

    pub fn registration_id(&self, seat: SeatId) -> Option<&str> {
        self.registration
            .as_ref()?
            .seats
            .get(usize::from(seat.0))
            .map(String::as_str)
    }

    /// Trusted callers expose printing only under the ordinary visibility rules.
    pub fn registered_printing<'a>(
        &self,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> Option<&'a CardPrinting> {
        let card = self.object(object).ok()?;
        let copy = card.registered_copy?;
        let registration = catalog.registered_deck(self.registration_id(card.owner)?)?;
        let entry = registration.entries.get(usize::from(copy.slot))?;
        (entry.slot == copy.slot && entry.card == card.definition && copy.copy < entry.quantity)
            .then_some(entry.printing.as_ref())
            .flatten()
    }

    pub(super) fn validate_registration(&self, catalog: &Catalog) -> Result<(), StateError> {
        let Some(registration) = &self.registration else {
            if self.config.format == GameFormat::Constructed
                || self.cards().any(|card| card.registered_copy.is_some())
            {
                return Err(StateError::InvalidSnapshot(
                    "physical registration is absent",
                ));
            }
            return Ok(());
        };
        if registration.seats.len() != self.players.len()
            || (self.config.format == GameFormat::Constructed && self.players.len() != 2)
        {
            return Err(StateError::InvalidSnapshot(
                "registration roster differs from the game",
            ));
        }
        let mut decks = Vec::new();
        let mut expected = BTreeSet::new();
        for (index, id) in registration.seats.iter().enumerate() {
            let seat = SeatId(index as u16);
            let deck = catalog
                .registered_deck(id)
                .ok_or(StateError::InvalidSnapshot(
                    "registration no longer binds to the Catalog",
                ))?;
            check_scope(deck, self.config.format)?;
            for entry in &deck.entries {
                for copy in 0..entry.quantity {
                    if !expected.insert((
                        seat,
                        RegisteredCopy {
                            slot: entry.slot,
                            copy,
                        },
                    )) {
                        return Err(StateError::InvalidSnapshot(
                            "duplicate issued registration slot",
                        ));
                    }
                }
            }
            decks.push(deck);
        }
        for card in self.cards() {
            if card.kind != ObjectKind::Card {
                if card.registered_copy.is_some() {
                    return Err(StateError::InvalidSnapshot(
                        "a token cannot occupy a registration slot",
                    ));
                }
                continue;
            }
            let copy = card.registered_copy.ok_or(StateError::InvalidSnapshot(
                "physical card has no registered copy",
            ))?;
            let entry = decks
                .get(usize::from(card.owner.0))
                .and_then(|deck| deck.entries.get(usize::from(copy.slot)))
                .filter(|entry| entry.slot == copy.slot && copy.copy < entry.quantity)
                .ok_or(StateError::InvalidSnapshot(
                    "physical copy is absent from its owner's registration",
                ))?;
            if entry.card != card.definition
                || matches!(entry.role, RegistrationRole::Commander { .. })
                    != card.commander.is_some()
                || !expected.remove(&(card.owner, copy))
            {
                return Err(StateError::InvalidSnapshot(
                    "physical card differs from its exact registered copy",
                ));
            }
        }
        if !expected.is_empty() {
            return Err(StateError::InvalidSnapshot(
                "registered physical cards are missing",
            ));
        }
        Ok(())
    }
}

fn check_scope(registration: &RegisteredDeck, format: GameFormat) -> Result<(), StateError> {
    let expected = match format {
        GameFormat::Commander => RegistrationScope::Commander,
        GameFormat::Constructed => RegistrationScope::ConstructedPrivate,
        GameFormat::Traditional => {
            return Err(StateError::Unsupported(
                "this game format has no native setup and turn contract",
            ));
        }
    };
    if registration.scope != expected {
        return Err(StateError::InvalidSetup(
            "registered deck scope differs from the actual format",
        ));
    }
    Ok(())
}

impl GameConfig {
    pub(super) fn check_registered_constructed_config(&self) -> Result<(), StateError> {
        if self.format == GameFormat::Constructed
            && (self.review_profile != CapabilityProfile::CommanderReview
                || self.starting_life != 20
                || self.opening_hand_size != 7
                || self.max_hand_size != 7
                || self.poison_to_lose != 10
                || self.free_mulligans.is_some_and(|count| count != 0)
                || self.first_player_draws_on_turn_one == Some(true))
        {
            return Err(StateError::Unsupported(
                "this Constructed opening or review profile is not admitted",
            ));
        }
        Ok(())
    }
}
