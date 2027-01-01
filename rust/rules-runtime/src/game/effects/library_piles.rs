use serde::{Deserialize, Serialize};

use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state, path,
    pending_effect,
};
use crate::game::{
    artifacts::{Catalog, InstructionPath, Operation},
    events::{self, EventId, EventKind, ZoneContinuation, ZoneOptions, ZoneProgress, ZoneProposal},
    scheduler::{self, LibraryPileReply, SchedulerEvent, StackEntry},
    state::{ObjectRef, SeatId, StackId, State, Zone},
    wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target},
};

const OPPONENT: &str = "library_piles_opponent";
const DIVIDE: &str = "library_piles_divide";
const TAKE: &str = "library_piles_take";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PileRequest {
    stack: StackId,
    path: InstructionPath,
    reveal: EventId,
    actor: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    movement: Option<ZoneContinuation>,
}

enum Round {
    Opponent,
    Divide {
        opponent: SeatId,
    },
    Take {
        opponent: SeatId,
        first: Vec<ObjectRef>,
    },
    Move {
        first: Vec<ObjectRef>,
        take_first: bool,
    },
}

impl Round {
    fn actor(&self, owner: SeatId, opponent_divides: bool) -> Option<SeatId> {
        match self {
            Self::Opponent => Some(owner),
            Self::Divide { opponent } => Some(if opponent_divides { *opponent } else { owner }),
            Self::Take { opponent, .. } => Some(if opponent_divides { owner } else { *opponent }),
            Self::Move { .. } => None,
        }
    }

    fn accept(
        self,
        reply: &LibraryPileReply,
        opponents: &[SeatId],
        revealed: &[ObjectRef],
    ) -> Result<Self, Error> {
        match (self, reply) {
            (Self::Opponent, LibraryPileReply::Opponent { seat }) if opponents.contains(seat) => {
                Ok(Self::Divide { opponent: *seat })
            }
            (Self::Divide { opponent }, LibraryPileReply::Divide { first })
                if first.iter().all(|card| revealed.contains(card))
                    && first
                        .iter()
                        .enumerate()
                        .all(|(index, card)| !first[..index].contains(card)) =>
            {
                Ok(Self::Take {
                    opponent,
                    first: first.clone(),
                })
            }
            (Self::Take { first, .. }, LibraryPileReply::Take { first_pile }) => Ok(Self::Move {
                first,
                take_first: *first_pile,
            }),
            _ => Err(invalid_state(
                "library pile reply differs from its revealed domain or phase",
            )),
        }
    }
}

struct Window {
    owner: SeatId,
    opponent_divides: bool,
    opponents: Vec<SeatId>,
    revealed: Vec<ObjectRef>,
    round: Round,
}

impl Window {
    fn proposals(&self, state: &State, entry: &StackEntry) -> Result<Vec<ZoneProposal>, Error> {
        let Round::Move { first, take_first } = &self.round else {
            return Err(invalid_state("library pile move has no chosen pile"));
        };
        self.revealed
            .iter()
            .map(|&object| {
                let destination = if first.contains(&object) == *take_first {
                    Zone::Hand
                } else {
                    Zone::Graveyard
                };
                ZoneProposal::for_object(state, object, destination, None)
                    .map_err(|error| effect_error(entry, error))
            })
            .collect()
    }

    fn slot(&self) -> Result<ChoiceSlot, Error> {
        let (id, min, max, options) = match &self.round {
            Round::Opponent => (
                OPPONENT,
                1,
                1,
                self.opponents
                    .iter()
                    .map(|&seat| ChoiceValue::Target {
                        target: Target::Player { seat },
                    })
                    .collect(),
            ),
            Round::Divide { .. } => (
                DIVIDE,
                0,
                self.revealed.len() as u16,
                self.revealed
                    .iter()
                    .map(|&object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            ),
            Round::Take { .. } => (
                TAKE,
                1,
                1,
                ["first", "second"]
                    .map(|id| ChoiceValue::Option { id: id.into() })
                    .to_vec(),
            ),
            Round::Move { .. } => {
                return Err(invalid_state("library pile movement needs a zone choice"));
            }
        };
        Ok(ChoiceSlot {
            id: id.into(),
            min,
            max,
            options,
        })
    }

    fn reply(&self, selection: &Selection) -> Result<LibraryPileReply, Error> {
        let invalid = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "reply is outside the offered library pile choice",
            )
        };
        let slot = self.slot()?;
        let values = match selection.choices.as_slice() {
            [] if slot.min == 0 => &[][..],
            [input] if input.slot == slot.id => input.values.as_slice(),
            _ => return Err(invalid()),
        };
        if !(usize::from(slot.min)..=usize::from(slot.max)).contains(&values.len())
            || !values.iter().all(|value| slot.options.contains(value))
            || !values
                .iter()
                .enumerate()
                .all(|(index, value)| !values[..index].contains(value))
        {
            return Err(invalid());
        }
        match (&self.round, values) {
            (
                Round::Opponent,
                [
                    ChoiceValue::Target {
                        target: Target::Player { seat },
                    },
                ],
            ) => Ok(LibraryPileReply::Opponent { seat: *seat }),
            (Round::Divide { .. }, cards) => Ok(LibraryPileReply::Divide {
                first: cards
                    .iter()
                    .map(|value| match value {
                        ChoiceValue::Target {
                            target: Target::Object { object },
                        } => Ok(*object),
                        _ => Err(invalid()),
                    })
                    .collect::<Result<_, _>>()?,
            }),
            (Round::Take { .. }, [ChoiceValue::Option { id }]) => Ok(LibraryPileReply::Take {
                first_pile: id == "first",
            }),
            _ => Err(invalid()),
        }
    }
}

fn living_opponents(state: &State, owner: SeatId) -> Vec<SeatId> {
    scheduler::apnap_order(state)
        .into_iter()
        .filter(|seat| *seat != owner)
        .collect()
}

impl PileRequest {
    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }
    pub(crate) fn held_zone_choice(&self) -> Option<&events::ZoneChoice> {
        self.movement.as_ref().map(ZoneContinuation::choice)
    }

    fn window(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Window, Error> {
        let Operation::PublicLibraryPiles { opponent_divides } =
            path::operation_at(catalog, entry, &self.path)?
        else {
            return Err(invalid_state(
                "library pile request lost its authored effect",
            ));
        };
        if !entry.targets_checked || self.stack != entry.id {
            return Err(invalid_state(
                "library pile request lost its resolving frame",
            ));
        }
        let owner = entry.object.controller;
        let row = events::event_at(state, self.reveal)
            .filter(|event| event.cause == super::cause(entry))
            .ok_or_else(|| invalid_state("library piles lack the original public reveal"))?;
        let EventKind::SelectedLibraryRevealed {
            owner: reveal_owner,
            contents,
        } = &row.kind
        else {
            return Err(invalid_state(
                "library piles require a public library reveal",
            ));
        };
        let revealed = state.scry_candidates(owner, 5)?;
        let exact = !revealed.is_empty()
            && contents.len() == revealed.len()
            && contents.iter().zip(&revealed).all(|(face, object)| {
                face.object == *object
                    && state
                        .object(*object)
                        .is_ok_and(|card| card.definition == face.definition)
            });
        if *reveal_owner != owner || !exact {
            return Err(invalid_state(
                "library piles changed the exact revealed library prefix",
            ));
        }
        let opponents = living_opponents(state, owner);
        let mut round = match opponents.as_slice() {
            [] => return Err(invalid_state("library piles no longer have an opponent")),
            [opponent] => Round::Divide {
                opponent: *opponent,
            },
            _ => Round::Opponent,
        };
        for event in events::events_after(state, self.reveal) {
            let EventKind::Scheduler(SchedulerEvent::LibraryPileReply {
                actor,
                stack,
                path,
                reply,
            }) = &event.kind
            else {
                continue;
            };
            if *stack != self.stack {
                continue;
            }
            if *path != self.path
                || event.cause != Some(self.reveal)
                || round.actor(owner, *opponent_divides) != Some(*actor)
            {
                return Err(invalid_state(
                    "library pile receipt lost its authored phase and actor",
                ));
            }
            round = round.accept(reply, &opponents, &revealed)?;
        }
        Ok(Window {
            owner,
            opponent_divides: *opponent_divides,
            opponents,
            revealed,
            round,
        })
    }

    fn zone_options(&self) -> ZoneOptions {
        ZoneOptions {
            cause: Some(self.reveal),
            ..Default::default()
        }
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let window = self.window(state, catalog, entry)?;
        if let Some(movement) = &self.movement {
            if self.actor != movement.choice().actor
                || window.proposals(state, entry)? != movement.proposals()
                || &self.zone_options() != movement.options()
            {
                return Err(invalid_state(
                    "library pile continuation changed its chosen movement",
                ));
            }
            events::validate_zone_continuation(state, catalog, movement)
                .map_err(|error| effect_error(entry, error))
        } else if window.round.actor(window.owner, window.opponent_divides) == Some(self.actor) {
            Ok(())
        } else {
            Err(invalid_state(
                "library pile continuation changed its current choice actor",
            ))
        }
    }

    pub(super) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        if let Some(movement) = &self.movement {
            scheduler::zone_choice_slot(movement.choice())
        } else {
            self.window(state, catalog, entry)?.slot()
        }
    }

    fn pending(self, entry: &StackEntry) -> EffectProgress {
        pending_effect(
            entry,
            PendingInstruction::PublicLibraryPiles {
                request: Box::new(self),
            },
        )
    }

    fn finish_move(
        mut self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: ZoneProgress,
    ) -> Result<EffectProgress, Error> {
        match progress {
            ZoneProgress::Complete(draft) => {
                events::commit_zone_change_with_demands(state, catalog, draft, Default::default())
                    .map_err(|error| effect_error(entry, error))?;
                Ok(completed(true))
            }
            ZoneProgress::Awaiting(movement) => {
                self.actor = movement.choice().actor;
                self.movement = Some(movement);
                Ok(self.pending(entry))
            }
        }
    }

    pub(super) fn resume(
        mut self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        self.validate(state, catalog, entry)?;
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "library piles belong to another actor",
            ));
        }
        if let Some(movement) = self.movement.take() {
            let answer = scheduler::decode_zone_choice(movement.choice(), selection)?;
            let progress = events::resume_zone_change(state, catalog, movement, answer)
                .map_err(|error| effect_error(entry, error))?;
            return self.finish_move(state, catalog, entry, progress);
        }
        let window = self.window(state, catalog, entry)?;
        let reply = window.reply(selection)?;
        events::emit_caused(
            state,
            self.reveal,
            EventKind::Scheduler(SchedulerEvent::LibraryPileReply {
                actor,
                stack: self.stack,
                path: self.path.clone(),
                reply,
            }),
        )
        .map_err(|error| effect_error(entry, error))?;
        let window = self.window(state, catalog, entry)?;
        if let Some(actor) = window.round.actor(window.owner, window.opponent_divides) {
            self.actor = actor;
            return Ok(self.pending(entry));
        }
        let progress = events::prepare_zone_with_options(
            state,
            catalog,
            window.proposals(state, entry)?,
            self.zone_options(),
        )
        .map_err(|error| effect_error(entry, error))?;
        self.finish_move(state, catalog, entry, progress)
    }
}

pub(super) fn begin(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let owner = entry.object.controller;
    if !entry.targets_checked {
        return Err(invalid_state("library piles require resolution preflight"));
    }
    if living_opponents(state, owner).is_empty() {
        return Ok(completed(false));
    }
    let cards = state.scry_candidates(owner, 5)?;
    let Some(reveal) =
        events::publish_selected_library_reveal(state, owner, &cards, super::cause(entry))
            .map_err(|error| effect_error(entry, error))?
    else {
        return Ok(completed(false));
    };
    let mut request = PileRequest {
        stack: entry.id,
        path: path.clone(),
        reveal,
        actor: owner,
        movement: None,
    };
    let window = request.window(state, catalog, entry)?;
    request.actor = window
        .round
        .actor(owner, window.opponent_divides)
        .ok_or_else(|| invalid_state("new library piles unexpectedly have a chosen result"))?;
    Ok(request.pending(entry))
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::{
        Game,
        artifacts::{
            AbilityKind, CardDefinition, CardType, ManaCost, fixture_ability,
            fixture_card_provenance, fixture_catalog_v6,
        },
        state::{Fixture, FixtureCard, FixturePlayer, GameConfig},
        wire::{Action, ChoiceInput, Command, Viewer},
    };
    use std::sync::Arc;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);

    fn command(
        game: &Game,
        seat: SeatId,
        action: impl Fn(&Action) -> bool,
        choices: Vec<ChoiceInput>,
    ) -> Command {
        let decision = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| action(&offer.action))
            .unwrap();
        Command {
            pilot: seat,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection { choices },
        }
    }

    fn input(id: &str, values: Vec<ChoiceValue>) -> ChoiceInput {
        ChoiceInput {
            slot: id.into(),
            values,
        }
    }

    #[test]
    fn public_library_piles_replay_roles_both_directions_and_allow_empty_piles() {
        for opponent_divides in [false, true] {
            let id = "49811863-ca1a-4e52-83c4-ef1a3b62c1fc";
            let spell = CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: "Public Division".into(),
                card_types: vec![CardType::Sorcery],
                legendary: false,
                basic: false,
                token: false,
                subtypes: vec![],
                power: None,
                toughness: None,
                keywords: vec![],
                colors: vec![],
                color_identity: vec![],
                mana_cost: Some(ManaCost {
                    generic: 0,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                saga_final_chapter: None,
                abilities: vec![fixture_ability(
                    format!("{id}:spell"),
                    AbilityKind::Spell,
                    vec![],
                    vec![Operation::PublicLibraryPiles { opponent_divides }],
                )],
                source: fixture_card_provenance(),
            };
            let catalog = Arc::new(fixture_catalog_v6(vec![spell]).unwrap());
            let card = |zone| FixtureCard {
                definition: id.into(),
                owner: A,
                controller: A,
                zone,
                tapped: false,
                commander: false,
            };
            let mut game = Game::from_checked_fixture(
                catalog.clone(),
                Fixture {
                    game_id: "exact-library-piles".into(),
                    seed: 51,
                    first_player: A,
                    config: GameConfig::default(),
                    players: ["A", "B", "C"]
                        .into_iter()
                        .map(|label| FixturePlayer {
                            label: label.into(),
                            life: 40,
                        })
                        .collect(),
                    cards: vec![
                        card(Zone::Hand),
                        card(Zone::Library),
                        card(Zone::Library),
                        card(Zone::Library),
                    ],
                },
            )
            .unwrap();
            let revealed = game.trusted_state().scry_candidates(A, 5).unwrap();
            let cast = command(
                &game,
                A,
                |action| matches!(action, Action::Cast { .. }),
                vec![],
            );
            game.submit(&cast).unwrap();
            for actor in [A, B, C] {
                let pass = command(&game, actor, |action| *action == Action::Pass, vec![]);
                game.submit(&pass).unwrap();
            }
            let choice = |game: &Game, actor, slot, values| {
                command(
                    game,
                    actor,
                    |action| *action == Action::Choose,
                    vec![input(slot, values)],
                )
            };
            let invalid = choice(
                &game,
                A,
                OPPONENT,
                vec![ChoiceValue::Target {
                    target: Target::Player { seat: A },
                }],
            );
            let held = game.snapshot();
            assert_eq!(
                game.submit(&invalid).unwrap_err().code,
                ErrorCode::InvalidSelection
            );
            assert_eq!(game.snapshot(), held);
            let opponent = choice(
                &game,
                A,
                OPPONENT,
                vec![ChoiceValue::Target {
                    target: Target::Player { seat: C },
                }],
            );
            game.submit(&opponent).unwrap();

            let divider = if opponent_divides { C } else { A };
            let chooser = if opponent_divides { A } else { C };
            assert_eq!(game.decision_owner(), Some(divider));
            assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
            let target = ChoiceValue::Target {
                target: Target::Object {
                    object: revealed[0],
                },
            };
            let invalid = choice(&game, divider, DIVIDE, vec![target.clone(), target]);
            let held = game.snapshot();
            assert_eq!(
                game.submit(&invalid).unwrap_err().code,
                ErrorCode::InvalidSelection
            );
            assert_eq!(game.snapshot(), held);
            let divide = choice(&game, divider, DIVIDE, vec![]);
            game.submit(&divide).unwrap();
            assert_eq!(game.decision_owner(), Some(chooser));
            let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
            let take = choice(
                &game,
                chooser,
                TAKE,
                vec![ChoiceValue::Option {
                    id: "second".into(),
                }],
            );
            let actual = game.submit(&take).unwrap();
            assert_eq!(actual.events, replay.submit(&take).unwrap().events);
            assert_eq!(game.snapshot(), replay.snapshot());
            assert!(revealed.iter().all(|object| {
                game.trusted_state()
                    .objects_in(A, Zone::Hand)
                    .contains(&object.id)
            }));
        }
    }
}
