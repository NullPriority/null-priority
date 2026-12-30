//! Principal-scoped reads from the authoritative native match.

pub mod browser;
pub mod events;

use super::artifacts::{CardId, CardType, Catalog, Keyword};
use super::combat::{AttackAssignment, BlockAssignment};
use super::layers::effective_creature;
use super::scheduler::{self, StackKind, TurnState};
use super::state::{Card, GameResult, ObjectRef, SeatId, StackId, State, Zone};
use super::wire::{Decision, Error, ErrorCode, Target, Viewer};

#[derive(Clone, Debug)]
pub struct Observation {
    pub game_id: String,
    pub viewer: Viewer,
    pub revision: u64,
    pub event: u64,
    pub passes: usize,
    pub turn: TurnState,
    pub players: Vec<PlayerView>,
    pub stack: Vec<StackView>,
    pub attacks: Vec<AttackAssignment>,
    pub blocks: Vec<BlockAssignment>,
    pub result: Option<GameResult>,
    pub decision: Option<Decision>,
}

#[derive(Clone, Debug)]
pub struct PlayerView {
    pub seat: SeatId,
    pub label: String,
    pub life: i32,
    pub poison: u32,
    pub energy: u32,
    pub turns_begun: u64,
    pub land_plays_remaining: u32,
    pub eliminated: bool,
    pub mana: [u32; 6],
    pub hand_count: usize,
    pub library_count: usize,
    pub hand: Vec<CardView>,
    pub known_library_top: Vec<CardView>,
    pub battlefield: Vec<CardView>,
    pub graveyard: Vec<CardView>,
    pub exile: Vec<CardView>,
    pub command: Vec<CardView>,
}

#[derive(Clone, Debug)]
pub struct CardView {
    /// Typed address for native policy and authorized choice handling.
    pub reference: ObjectRef,
    /// Scoped view key for applications. Never serialize the typed address to clients.
    pub public_ref: String,
    pub definition: Option<CardId>,
    pub name: Option<String>,
    pub owner: SeatId,
    pub controller: SeatId,
    pub tapped: bool,
    pub face_down: bool,
    pub card_types: Vec<CardType>,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: Vec<Keyword>,
}

#[derive(Clone, Debug)]
pub struct StackView {
    pub id: StackId,
    pub kind: StackKind,
    pub controller: SeatId,
    pub definition: Option<CardId>,
    pub name: Option<String>,
    pub source: Option<ObjectRef>,
    pub targets: Vec<Target>,
}

impl Observation {
    pub fn player(&self, seat: SeatId) -> Option<&PlayerView> {
        self.players.iter().find(|player| player.seat == seat)
    }

    pub fn visible_card(&self, reference: ObjectRef) -> Option<&CardView> {
        self.players.iter().find_map(|player| {
            [
                &player.hand,
                &player.known_library_top,
                &player.battlefield,
                &player.graveyard,
                &player.exile,
                &player.command,
            ]
            .into_iter()
            .flatten()
            .find(|row| row.reference == reference)
        })
    }
}

pub fn observe(
    catalog: &Catalog,
    state: &State,
    viewer: Viewer,
    decision: Option<Decision>,
) -> Result<Observation, Error> {
    let viewer_seat = match viewer {
        Viewer::Seat(seat) => {
            let player = state.player(seat).map_err(|_| {
                Error::new(
                    ErrorCode::ForeignPilot,
                    "The observed seat is outside this match",
                )
            })?;
            player.in_game.then_some(seat)
        }
        Viewer::Spectator => None,
    };
    let viewer = viewer_seat.map_or(Viewer::Spectator, Viewer::Seat);
    let mut players = Vec::new();
    for player in state.players() {
        let seat = player.id;
        let zone = |zone| cards_in(state, seat, zone);
        let authorized = |card: &Card| hidden_visible(state, card, viewer_seat);
        let project = |card| card_view(state, catalog, card, authorized(card));
        let hand = zone(Zone::Hand)
            .filter(|card| authorized(card))
            .map(project);
        let library = state.objects_in(seat, Zone::Library);
        let known_library_top = library
            .iter()
            .rev()
            .map_while(|id| state.card(*id))
            .take_while(|card| authorized(card))
            .map(project);
        let mut exile = zone(Zone::Exile)
            .map(project)
            .collect::<Result<Vec<_>, _>>()?;
        exile.sort_by(|left, right| left.public_ref.cmp(&right.public_ref));
        players.push(PlayerView {
            seat,
            label: player.label.clone(),
            life: player.life,
            poison: player.poison,
            energy: player.energy,
            turns_begun: player.turns_begun,
            land_plays_remaining: player.land_plays_remaining,
            eliminated: !player.in_game,
            mana: player.mana,
            hand_count: state.objects_in(seat, Zone::Hand).len(),
            library_count: library.len(),
            hand: hand.collect::<Result<_, _>>()?,
            known_library_top: known_library_top.collect::<Result<_, _>>()?,
            battlefield: zone(Zone::Battlefield)
                .map(project)
                .collect::<Result<_, _>>()?,
            graveyard: zone(Zone::Graveyard)
                .map(project)
                .collect::<Result<_, _>>()?,
            exile,
            command: zone(Zone::Command).map(project).collect::<Result<_, _>>()?,
        });
    }
    let mut observation = Observation {
        game_id: state.game_id().into(),
        viewer,
        revision: state.revision(),
        event: super::events::journal(state)
            .last()
            .map_or(0, |event| event.id.0),
        passes: scheduler::priority_pass_count(state),
        turn: scheduler::turn(state).clone(),
        players,
        stack: Vec::new(),
        attacks: state.combat().attacks().collect(),
        blocks: state.combat().blocks().collect(),
        result: state.result(),
        decision: decision.filter(|decision| Some(decision.actor) == viewer_seat),
    };
    observation.stack = scheduler::stack(state)
        .iter()
        .map(|entry| {
            let object = &entry.object;
            let public_source = object
                .source
                .and_then(|reference| state.object(reference).ok())
                .is_some_and(|card| {
                    hidden_visible(state, card, viewer_seat)
                        || (!card.face_down
                            && matches!(
                                card.zone,
                                Zone::Battlefield
                                    | Zone::Graveyard
                                    | Zone::Exile
                                    | Zone::Command
                                    | Zone::Stack
                            ))
                });
            let definition = public_source
                .then(|| catalog.card(&object.program.card))
                .flatten();
            StackView {
                id: entry.id,
                kind: object.kind,
                controller: object.controller,
                definition: definition.map(|definition| definition.id.clone()),
                name: definition.map(|definition| definition.name.clone()),
                source: object
                    .source
                    .filter(|source| observation.visible_card(*source).is_some()),
                targets: object
                    .targets
                    .iter()
                    .copied()
                    .filter(|target| match target {
                        Target::Player { seat } => observation.player(*seat).is_some(),
                        Target::Object { object } => observation.visible_card(*object).is_some(),
                        Target::Stack { stack } => scheduler::stack(state)
                            .iter()
                            .any(|entry| entry.id == *stack),
                    })
                    .collect(),
            }
        })
        .collect();
    Ok(observation)
}

fn cards_in(state: &State, seat: SeatId, zone: Zone) -> impl Iterator<Item = &Card> {
    state
        .objects_in(seat, zone)
        .iter()
        .filter_map(move |id| state.card(*id))
}

fn hidden_visible(state: &State, card: &Card, viewer: Option<SeatId>) -> bool {
    if viewer.is_some_and(|seat| card.revealed_to.contains(&seat)) {
        return true;
    }
    // A private reveal never becomes public just because a nonviewer leaves.
    let public = !state.players().is_empty()
        && state
            .players()
            .iter()
            .all(|player| card.revealed_to.contains(&player.id));
    if public {
        return true;
    }
    viewer.is_some_and(|seat| {
        card.known_to.contains(&seat)
            || (!card.face_down && card.zone == Zone::Hand && card.owner == seat)
            || (card.face_down && card.zone == Zone::Battlefield && card.controller == seat)
    })
}

fn card_view(
    state: &State,
    catalog: &Catalog,
    card: &Card,
    authorized: bool,
) -> Result<CardView, Error> {
    let visible = authorized
        || !card.face_down
            && matches!(
                card.zone,
                Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Command
            );
    let mut view = CardView {
        reference: card.reference(),
        public_ref: card.public_ref.clone(),
        definition: None,
        name: None,
        owner: card.owner,
        controller: card.controller,
        tapped: card.tapped,
        face_down: card.face_down,
        card_types: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
    };
    if visible {
        let definition = catalog.card(&card.definition).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "The observed object has no catalog entry",
            )
        })?;
        view.definition = Some(definition.id.clone());
        view.name = Some(definition.name.clone());
        view.card_types = definition.card_types.clone();
        if let Some(effective) = effective_creature(state, catalog, card.reference())? {
            view.power = Some(effective.power);
            view.toughness = Some(effective.toughness);
            view.keywords = effective.keywords;
        } else if card.zone != Zone::Battlefield {
            view.power = definition.power;
            view.toughness = definition.toughness;
            view.keywords = definition.keywords.clone();
        }
    }
    Ok(view)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, ManaColor, fixture_catalog,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    #[test]
    fn private_library_reveal_stays_private_after_elimination_and_ends_on_shuffle() {
        let id = "60000000-0000-4000-8000-000000000001";
        let catalog = fixture_catalog(vec![CardDefinition {
            id: id.into(),
            name: "Private fixture Mountain".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            token: false,
            subtypes: vec!["Mountain".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Red],
            mana_cost: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:fixture:mana"),
                kind: AbilityKind::Mana {
                    output: ManaColor::Red,
                },
                targets: Vec::new(),
                instructions: Vec::new(),
            }],
            static_modifiers: Vec::new(),
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
        }])
        .unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "private-reveal-view".into(),
                seed: 13,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B", "C"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let reference = state.cards().next().unwrap().reference();
        state
            .object_mut(reference)
            .unwrap()
            .revealed_to
            .extend([owner, SeatId(1)]);
        let library = |state: &State, viewer: Viewer| {
            let scoped = observe(&catalog, state, viewer, None).unwrap();
            if viewer == Viewer::Spectator {
                assert!(
                    !browser::capture(&scoped)
                        .unwrap()
                        .to_string()
                        .contains("Private fixture Mountain")
                );
            }
            scoped.player(owner).unwrap().known_library_top.len()
        };
        assert_eq!(1, library(&state, Viewer::Seat(SeatId(1))));
        assert_eq!(0, library(&state, Viewer::Spectator));
        state.eliminate_many(&[SeatId(2)]).unwrap();
        assert_eq!(1, library(&state, Viewer::Seat(SeatId(1))));
        assert_eq!(0, library(&state, Viewer::Spectator));
        state.shuffle_library(owner).unwrap();
        assert_eq!(0, library(&state, Viewer::Seat(SeatId(1))));
        assert_eq!(0, library(&state, Viewer::Spectator));
    }
}
