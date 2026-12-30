//! Physical registration from the exact verified Catalog and ordered copies.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{
    CardId, Catalog, FixtureCard, GameConfig, GameFormat, ObjectKind, ObjectRef, SeatId, State,
    StateError, StockImportOrigin, StockOpeningProof, Zone,
};
use crate::game::artifacts::{
    AbilityKind, CapabilityProfile, CardDefinition, CardPrinting, CardType, CommanderPairingKind,
    CommanderPermission, RegisteredDeck, RegisteredDeckEntry, RegistrationRole, RegistrationScope,
    trigger::validate_saga_final_chapter,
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

/// Trusted setup request retaining the exact physical slots of each authorized
/// list while the Catalog resolves its unique immutable registration.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OrderedMatchSetup {
    pub game_id: String,
    pub first_player: SeatId,
    pub seed: u64,
    pub config: GameConfig,
    pub players: Vec<OrderedSeatSetup>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OrderedSeatSetup {
    pub label: String,
    pub entries: Vec<RegisteredDeckEntry>,
}

pub fn resolve_ordered_setup(
    catalog: &Catalog,
    setup: OrderedMatchSetup,
) -> Result<RegisteredMatchSetup, StateError> {
    let OrderedMatchSetup {
        game_id,
        first_player,
        seed,
        config,
        players,
    } = setup;
    let scope = registration_scope(config.format)?;
    let players = players
        .into_iter()
        .map(|player| {
            let registration = catalog
                .lookup_registered_deck(scope, config.review_profile, &player.entries)
                .map_err(StateError::Deck)?;
            Ok(RegisteredSeatSetup {
                label: player.label,
                registration_id: registration.id.clone(),
            })
        })
        .collect::<Result<Vec<_>, StateError>>()?;
    Ok(RegisteredMatchSetup {
        game_id,
        first_player,
        seed,
        config,
        players,
    })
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

pub(super) struct OpeningCard {
    pub(super) definition: CardId,
    pub(super) commander: bool,
    pub(super) registered_copy: Option<RegisteredCopy>,
}

impl State {
    pub(super) fn insert_opening_inventory(
        &mut self,
        seat: SeatId,
        cards: impl IntoIterator<Item = OpeningCard>,
    ) -> Result<(), StateError> {
        for OpeningCard {
            definition,
            commander,
            registered_copy,
        } in cards
        {
            let object = self.insert_card(
                FixtureCard {
                    definition,
                    owner: seat,
                    controller: seat,
                    zone: if commander {
                        Zone::Command
                    } else {
                        Zone::Library
                    },
                    tapped: false,
                    commander,
                },
                ObjectKind::Card,
            )?;
            if let Some(copy) = registered_copy {
                self.object_mut(object)?.registered_copy = Some(copy);
            }
        }
        self.shuffle_opening(seat)
    }

    pub fn new_registered(
        catalog: &Catalog,
        setup: RegisteredMatchSetup,
    ) -> Result<Self, StateError> {
        Self::build_registered(catalog, setup, None)
    }

    pub(in crate::game) fn new_verified_stock_registered(
        catalog: &Catalog,
        setup: RegisteredMatchSetup,
        origin: StockImportOrigin,
        proof: StockOpeningProof,
    ) -> Result<Self, StateError> {
        if catalog.schema_version() < 6
            || setup.players.len() != 2
            || setup.config.format != GameFormat::Commander
        {
            return Err(StateError::Unsupported(
                "verified stock fresh Commander opening",
            ));
        }
        Self::build_registered(catalog, setup, Some((origin, proof)))
    }

    fn build_registered(
        catalog: &Catalog,
        setup: RegisteredMatchSetup,
        stock: Option<(StockImportOrigin, StockOpeningProof)>,
    ) -> Result<Self, StateError> {
        let RegisteredMatchSetup {
            game_id,
            first_player,
            seed,
            mut config,
            players,
        } = setup;
        config.select_catalog_rules(catalog)?;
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
        if let Some((origin, proof)) = stock {
            state.rng.install_stock_opening(origin, proof)?;
        }
        state.registration = Some(MatchRegistration {
            seats: players
                .into_iter()
                .map(|player| player.registration_id)
                .collect(),
        });
        for (index, registration) in registrations.into_iter().enumerate() {
            let seat = SeatId(index as u16);
            let cards = registration.entries.iter().flat_map(|entry| {
                (0..entry.quantity).map(move |copy| OpeningCard {
                    definition: entry.card.clone(),
                    commander: matches!(entry.role, RegistrationRole::Commander { .. }),
                    registered_copy: Some(RegisteredCopy {
                        slot: entry.slot,
                        copy,
                    }),
                })
            });
            state.insert_opening_inventory(seat, cards)?;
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

    pub fn deck_name<'a>(&'a self, catalog: &'a Catalog, seat: SeatId) -> Option<&'a str> {
        let player = self.player(seat).ok()?;
        if let Some(id) = self.registration_id(seat) {
            return catalog.registered_deck(id).map(|deck| deck.name.as_str());
        }
        player.imported_deck_name.as_deref()
    }

    /// Resolves the immutable registered slot of a live occurrence for a trusted codec.
    pub fn registered_copy(&self, object: ObjectRef) -> Result<Option<RegisteredCopy>, StateError> {
        Ok(self.object(object)?.registered_copy)
    }

    pub fn registered_deck<'a>(
        &self,
        catalog: &'a Catalog,
        seat: SeatId,
    ) -> Option<&'a RegisteredDeck> {
        catalog.registered_deck(self.registration_id(seat)?)
    }

    pub fn commander_pairing(
        &self,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Option<CommanderPairingKind> {
        self.registered_deck(catalog, seat)?.commander_pairing
    }

    pub fn is_registered_commander_pair(&self, catalog: &Catalog, seat: SeatId) -> bool {
        self.registered_deck(catalog, seat)
            .is_some_and(|deck| deck.commanders().count() == 2)
    }

    /// Collect all `CommanderPermission` abilities from a seat's designated commanders.
    pub fn commander_permissions<'a>(
        &self,
        catalog: &'a Catalog,
        seat: SeatId,
    ) -> Vec<&'a CommanderPermission> {
        let mut permissions = Vec::new();
        if let Some(deck) = self.registered_deck(catalog, seat) {
            for entry in deck.commanders() {
                if let Some(card) = catalog.card(&entry.card) {
                    collect_commander_permissions(card, &mut permissions);
                }
            }
            return permissions;
        }
        for card in self
            .cards()
            .filter(|card| card.owner == seat && card.commander.is_some())
        {
            if let Some(def) = catalog.card(&card.definition) {
                collect_commander_permissions(def, &mut permissions);
            }
        }
        permissions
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
        let entry = lookup_registered_entry(registration, copy)?;
        (entry.card == card.definition)
            .then_some(entry.printing.as_ref())
            .flatten()
    }

    pub fn registered_printing_faces<'a>(
        &self,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> &'a [String] {
        self.registered_printing(catalog, object)
            .map_or(&[], |printing| printing.faces.as_slice())
    }

    pub fn registered_printing_face<'a>(
        &self,
        catalog: &'a Catalog,
        object: ObjectRef,
        face_index: usize,
    ) -> Option<&'a str> {
        self.registered_printing_faces(catalog, object)
            .get(face_index)
            .map(String::as_str)
    }

    pub fn is_registered_multiface(&self, catalog: &Catalog, object: ObjectRef) -> bool {
        self.registered_printing_faces(catalog, object).len() > 1
    }

    pub fn is_registered_saga(&self, catalog: &Catalog, object: ObjectRef) -> bool {
        let Ok(card) = self.object(object) else {
            return false;
        };
        let Some(def) = catalog.card(&card.definition) else {
            return false;
        };
        !def.token && def.has_type(CardType::Enchantment) && has_saga_subtype(def)
    }

    /// Validate optional Saga `final_chapter` metadata against the pinned Catalog schema.
    /// Glue note: wire into `validate_registration` once `CardDefinition` carries `final_chapter`.
    pub fn validate_saga_chapter_metadata(
        &self,
        catalog: &Catalog,
        card: &CardDefinition,
        final_chapter: Option<u32>,
    ) -> Result<(), StateError> {
        if final_chapter.is_some() && (card.token || !card.has_type(CardType::Enchantment)) {
            return Err(StateError::InvalidSnapshot(
                "Saga chapter metadata requires a non-token Enchantment",
            ));
        }
        validate_saga_final_chapter(has_saga_subtype(card), final_chapter, catalog.schema_version())
            .map_err(StateError::InvalidSnapshot)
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
            if catalog.schema_version() < 6 && deck.commander_pairing.is_some() {
                return Err(StateError::InvalidSnapshot(
                    "commander pairing requires schema-v6",
                ));
            }
            for entry in &deck.entries {
                if catalog.schema_version() < 6
                    && matches!(entry.role, RegistrationRole::Commander { ordinal } if ordinal != 0)
                {
                    return Err(StateError::InvalidSnapshot(
                        "paired commander ordinal requires schema-v6",
                    ));
                }
                if let Some(def) = catalog.card(&entry.card) {
                    // Glue note: once `CardType::Kindred` lands in `artifacts.rs`, preserve
                    // Kindred type-combination checks here without rejecting valid Kindred cards.
                    if has_saga_subtype(def)
                        && (catalog.schema_version() < 6 || !def.has_type(CardType::Enchantment))
                    {
                        return Err(StateError::InvalidSnapshot(
                            "registered Saga requires a schema-v6 Enchantment",
                        ));
                    }
                }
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
                .and_then(|deck| lookup_registered_entry(deck, copy))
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

fn has_saga_subtype(card: &CardDefinition) -> bool {
    card.subtypes
        .iter()
        .any(|subtype| subtype.eq_ignore_ascii_case("saga"))
}

fn collect_commander_permissions<'a>(
    card: &'a CardDefinition,
    out: &mut Vec<&'a CommanderPermission>,
) {
    for ability in &card.abilities {
        if let AbilityKind::CommanderPermission { permission } = &ability.kind {
            out.push(permission);
        }
    }
}

fn registration_scope(format: GameFormat) -> Result<RegistrationScope, StateError> {
    match format {
        GameFormat::Commander => Ok(RegistrationScope::Commander),
        GameFormat::Constructed => Ok(RegistrationScope::ConstructedPrivate),
        GameFormat::Traditional => Err(StateError::Unsupported(
            "this game format has no native setup and turn contract",
        )),
    }
}

fn lookup_registered_entry(
    deck: &RegisteredDeck,
    copy: RegisteredCopy,
) -> Option<&RegisteredDeckEntry> {
    deck.entries
        .get(usize::from(copy.slot))
        .filter(|entry| entry.slot == copy.slot && copy.copy < entry.quantity)
}

fn check_scope(registration: &RegisteredDeck, format: GameFormat) -> Result<(), StateError> {
    let expected = registration_scope(format)?;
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
