//! Thin forwarding shim for `np_rules_view::events`.

use super::runtime_host::RuntimeViewHost;
use crate::game::artifacts::Catalog;
use crate::game::state::State;
use crate::game::wire::{Error, Viewer};

pub use np_rules_view::events::EventPage;

pub fn page(
    catalog: &Catalog,
    state: &State,
    viewer: Viewer,
    after: u64,
    limit: usize,
    newest: bool,
    before: Option<u64>,
) -> Result<EventPage, Error> {
    np_rules_view::events::page(&RuntimeViewHost, catalog, state, viewer, after, limit, newest, before)
}

pub fn trace_page(
    catalog: &Catalog,
    state: &State,
    viewer: Viewer,
    after: u64,
    limit: usize,
    newest: bool,
    before: Option<u64>,
) -> Result<EventPage, Error> {
    np_rules_view::events::trace_page(&RuntimeViewHost, catalog, state, viewer, after, limit, newest, before)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::Game;
    use crate::game::artifacts::fixture_catalog;
    use crate::game::events::{self, EventKind};
    use crate::game::state::{Fixture, FixturePlayer, GameConfig, SeatId, State, TraceLevel, Zone};
    use crate::game::wire::{Action, Command, Selection};
    use std::sync::Arc;

    #[test]
    fn configured_trace_filters_accepted_priority_bookkeeping_without_changing_live_activity() {
        let catalog = Arc::new(
            fixture_catalog(vec![super::super::fixture_land_definition(
                "60000000-0000-4000-8000-000000000002",
                "Trace fixture Mountain",
            )])
            .expect("valid trace fixture catalog"),
        );
        for level in [TraceLevel::Minimal, TraceLevel::Standard, TraceLevel::Debug] {
            let mut game = Game::from_checked_fixture(
                Arc::clone(&catalog),
                Fixture {
                    game_id: "view-trace".into(),
                    seed: 11,
                    first_player: SeatId(0),
                    config: GameConfig {
                        trace_level: level,
                        ..GameConfig::default()
                    },
                    players: ["A", "B"]
                        .into_iter()
                        .map(|label| FixturePlayer {
                            label: label.into(),
                            life: 40,
                        })
                        .collect(),
                    cards: Vec::new(),
                },
            )
            .unwrap();
            let actor = game.decision_owner().unwrap();
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            let pass = decision
                .offers
                .iter()
                .find(|offer| offer.action == Action::Pass)
                .unwrap();
            game.submit(&Command {
                pilot: actor,
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: pass.id,
                selection: Selection::default(),
            })
            .unwrap();
            let live = page(
                &catalog,
                game.trusted_state(),
                Viewer::Spectator,
                0,
                40,
                false,
                None,
            )
            .unwrap();
            assert!(
                serde_json::to_value(&live).unwrap()["events"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .any(|row| row["code"] == "priority.pass")
            );
            let trace = trace_page(
                &catalog,
                game.trusted_state(),
                Viewer::Spectator,
                0,
                40,
                false,
                None,
            )
            .unwrap();
            assert_eq!(
                serde_json::to_value(&trace).unwrap()["events"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .any(|row| row["code"] == "priority.pass"),
                level == TraceLevel::Debug
            );
            let reopened = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
            let restored = trace_page(
                &catalog,
                reopened.trusted_state(),
                Viewer::Spectator,
                0,
                40,
                false,
                None,
            )
            .unwrap();
            assert_eq!(
                serde_json::to_vec(&trace).unwrap(),
                serde_json::to_vec(&restored).unwrap()
            );
        }
    }

    #[test]
    fn activity_and_trace_redact_hidden_library_and_manifest_events_for_opponents() {
        let secret_id = "60000000-0000-4000-8000-000000000040";
        let secret_name = "SENTINEL_EVENT_SECRET_LAND";
        let catalog = fixture_catalog(vec![super::super::fixture_land_definition(
            secret_id,
            secret_name,
        )])
        .unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "view-events-privacy".into(),
                seed: 19,
                first_player: owner,
                config: GameConfig {
                    trace_level: TraceLevel::Debug,
                    ..GameConfig::default()
                },
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![crate::game::state::FixtureCard {
                    definition: secret_id.into(),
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
        events::emit(
            &mut state,
            EventKind::LibraryTopRevealed {
                owner,
                object: reference,
                definition: secret_id.into(),
            },
        )
        .unwrap();
        events::emit(
            &mut state,
            EventKind::LibraryAction {
                actor: owner,
                owner,
                action: events::LibraryActionKind::Surveil {
                    requested: 1,
                    looked: 1,
                    graveyard: 0,
                },
            },
        )
        .unwrap();
        events::emit(
            &mut state,
            EventKind::LibraryAction {
                actor: owner,
                owner,
                action: events::LibraryActionKind::Explore {
                    subject: reference,
                    creature: true,
                    departed: false,
                    revealed_land: true,
                    revealed_nonland: false,
                    graveyard: false,
                    counter_placed: false,
                },
            },
        )
        .unwrap();
        events::emit(
            &mut state,
            EventKind::SelectedLibraryRevealed {
                owner,
                contents: vec![events::ExileFace {
                    object: reference,
                    definition: secret_id.into(),
                }],
            },
        )
        .unwrap();
        events::emit(
            &mut state,
            EventKind::ObjectManifested {
                object: reference,
                controller: owner,
            },
        )
        .unwrap();

        for viewer in [Viewer::Seat(opponent), Viewer::Spectator] {
            let live = serde_json::to_string(&page(&catalog, &state, viewer, 0, 50, false, None).unwrap()).unwrap();
            let trace = serde_json::to_string(&trace_page(&catalog, &state, viewer, 0, 50, false, None).unwrap()).unwrap();
            for payload in [&live, &trace] {
                assert!(!payload.contains(secret_name));
                assert!(!payload.contains(secret_id));
                assert!(payload.contains("permanent.manifest"));
                assert!(payload.contains("library.reveal"));
            }
        }
    }
}
