//! Real compiled V4 private library controls for the grouped gate.

#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::Game;
use crate::game::artifacts::{CardId, Catalog};
use crate::game::events::{EventKind, LibraryActionKind};
use crate::game::scheduler;
use crate::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone,
};
use crate::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, ErrorCode, Selection, Target, Viewer,
};
use std::sync::Arc;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn pack() -> Arc<Catalog> {
    let file = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited compiled V4 pack");
    Arc::new(Catalog::from_json(&std::fs::read(file).unwrap()).unwrap())
}

fn definition(catalog: &Catalog, name: &str) -> CardId {
    catalog
        .cards()
        .find(|card| card.name == name)
        .expect("requested fixture card")
        .id
        .clone()
}

fn fixture(catalog: &Arc<Catalog>, rows: &[(&str, Zone)]) -> Game {
    let cards = rows
        .iter()
        .map(|(name, zone)| FixtureCard {
            definition: definition(catalog, name),
            owner: A,
            controller: A,
            zone: *zone,
            commander: false,
            tapped: false,
        })
        .collect();
    Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "real-v4-library".into(),
            seed: 208,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap()
}

fn target(object: ObjectRef) -> ChoiceValue {
    ChoiceValue::Target {
        target: Target::Object { object },
    }
}

fn answers(slot: &str, cards: &[ObjectRef]) -> ChoiceInput {
    ChoiceInput {
        slot: slot.into(),
        values: cards.iter().copied().map(target).collect(),
    }
}

fn command(
    game: &Game,
    actor: SeatId,
    filter: impl Fn(&Action) -> bool,
    choices: Vec<ChoiceInput>,
) -> Command {
    let decision = game
        .observe(Viewer::Seat(actor))
        .unwrap()
        .decision
        .expect("actor has the current decision");
    let offer = decision
        .offers
        .iter()
        .find(|offer| filter(&offer.action))
        .expect("real issued offer");
    Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection { choices },
    }
}

fn existing(game: &Game, catalog: &Catalog, zone: Zone, name: &str) -> ObjectRef {
    let id = definition(catalog, name);
    game.state
        .objects_in(A, zone)
        .iter()
        .filter_map(|id| game.state.card(*id))
        .find(|card| card.definition == id)
        .unwrap()
        .reference()
}

fn tap(game: &mut Game, reference: ObjectRef) {
    let input = command(
        game,
        A,
        |action| matches!(action, Action::Activate { source, .. } if *source == reference),
        vec![],
    );
    game.submit(&input).unwrap();
}

fn cast_and_resolve(game: &mut Game) {
    let cast = command(
        game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cast).unwrap();
    pass_round(game);
}

fn pass_round(game: &mut Game) {
    for actor in [A, B] {
        let pass = command(game, actor, |action| *action == Action::Pass, vec![]);
        game.submit(&pass).unwrap();
    }
}

fn rejected(game: &mut Game, input: &Command, expected: ErrorCode) {
    let prior = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(game.submit(input).unwrap_err().code, expected);
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), prior);
}

#[test]
#[ignore = "requires real Opt, Serum Visions and Preordain in NP_NATIVE_GAME_PACK_V4"]
fn actual_scry_keeps_draw_order_and_restores_the_private_partition() {
    let catalog = pack();
    for (spell, draw_first, looked) in [
        ("Serum Visions", true, 2),
        ("Preordain", false, 2),
        ("Opt", false, 1),
    ] {
        let mut game = fixture(
            &catalog,
            &[
                ("Forest", Zone::Library),
                ("Mountain", Zone::Library),
                ("Island", Zone::Library),
                ("Island", Zone::Battlefield),
                (spell, Zone::Hand),
            ],
        );
        let island = existing(&game, &catalog, Zone::Library, "Island");
        let mountain = existing(&game, &catalog, Zone::Library, "Mountain");
        let forest = existing(&game, &catalog, Zone::Library, "Forest");
        let mana = existing(&game, &catalog, Zone::Battlefield, "Island");
        tap(&mut game, mana);
        cast_and_resolve(&mut game);

        assert_eq!(
            game.state.objects_in(A, Zone::Hand).len(),
            usize::from(draw_first)
        );
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let (bottom, top, expected_draw) = match spell {
            "Serum Visions" => (mountain, vec![forest], island),
            "Preordain" => (island, vec![mountain], mountain),
            _ => (island, vec![], mountain),
        };
        for &looked_at in top.iter().chain([&bottom]) {
            assert!(game.state.library_known_to(A, looked_at));
            assert!(!game.state.library_known_to(B, looked_at));
        }
        let saved = game.snapshot();
        let mut restored = Game::restore(catalog.clone(), saved.clone()).unwrap();
        let pick = |action: &Action| *action == Action::Choose;
        let bad = command(
            &restored,
            A,
            pick,
            vec![
                answers("scry_top", &[bottom]),
                answers("scry_bottom", &[bottom]),
            ],
        );
        rejected(&mut restored, &bad, ErrorCode::InvalidSelection);
        let reply = command(
            &restored,
            A,
            pick,
            vec![answers("scry_top", &top), answers("scry_bottom", &[bottom])],
        );
        let result = restored.submit(&reply).unwrap();
        if spell == "Preordain"
            && let Some(directory) = std::env::var_os("NP_NATIVE_M2_2_CERT_RECEIPT_DIR")
        {
            // The paired verifier supplies a fresh private artifact directory.
            let path = std::path::PathBuf::from(directory).join("preordain-held-replay.json");
            let stream = std::fs::OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(path)
                .unwrap();
            serde_json::to_writer(
                stream,
                &serde_json::json!({
                    "case": "preordain_scry_then_draw",
                    "snapshot": &saved,
                    "commands": [&reply],
                    "final_snapshot": restored.snapshot(),
                }),
            )
            .unwrap();
        }
        assert_eq!(
            result
                .events
                .iter()
                .filter(|event| matches!(
                    event.kind,
                    EventKind::LibraryAction {
                        actor: A,
                        owner: A,
                        action: LibraryActionKind::Scry {
                            requested,
                            looked: observed,
                            bottom: 1,
                        }
                    } if requested == looked && observed == looked
                ))
                .count(),
            1
        );
        assert!(
            restored
                .state
                .objects_in(A, Zone::Hand)
                .contains(&expected_draw.id)
        );
        assert_eq!(restored.state.objects_in(A, Zone::Hand).len(), 1);
        assert_eq!(restored.state.top_of_library(A), Some(forest));
        assert_eq!(restored.state.library_known_to(A, forest), draw_first);
        assert!(!restored.state.library_known_to(B, forest));
        assert!(scheduler::stack(&restored.state).is_empty());
        rejected(&mut restored, &reply, ErrorCode::StaleRevision);
    }
}

#[test]
#[ignore = "requires real Rampant Growth in NP_NATIVE_GAME_PACK_V4"]
fn actual_basic_search_can_fail_to_find_and_only_moves_the_offered_basic_tapped() {
    let catalog = pack();
    let mut game = fixture(
        &catalog,
        &[
            ("Forest", Zone::Library),
            ("Grizzly Bears", Zone::Library),
            ("Island", Zone::Library),
            ("Forest", Zone::Battlefield),
            ("Mountain", Zone::Battlefield),
            ("Rampant Growth", Zone::Hand),
        ],
    );
    let forest = existing(&game, &catalog, Zone::Battlefield, "Forest");
    let mountain = existing(&game, &catalog, Zone::Battlefield, "Mountain");
    let basic = existing(&game, &catalog, Zone::Library, "Island");
    let nonbasic = existing(&game, &catalog, Zone::Library, "Grizzly Bears");
    tap(&mut game, forest);
    tap(&mut game, mountain);
    cast_and_resolve(&mut game);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let saved = game.snapshot();
    let pick = |action: &Action| *action == Action::Choose;
    for find in [false, true] {
        let mut restored = Game::restore(catalog.clone(), saved.clone()).unwrap();
        let bad = command(
            &restored,
            A,
            pick,
            vec![answers("search_cards", &[nonbasic])],
        );
        rejected(&mut restored, &bad, ErrorCode::InvalidSelection);
        let chosen = if find { vec![basic] } else { vec![] };
        let reply = command(&restored, A, pick, vec![answers("search_cards", &chosen)]);
        let result = restored.submit(&reply).unwrap();
        assert_eq!(result.events.iter().filter(|event| matches!(event.kind,
            EventKind::LibraryAction { actor: A, owner: A, action: LibraryActionKind::Search {
                searched: true, moved, shuffled: true,
            } } if moved == u32::from(find)
        )).count(), 1);
        assert_eq!(
            restored.state.objects_in(A, Zone::Library).len(),
            3 - usize::from(find)
        );
        let resulting_basic = restored.state.card(basic.id).unwrap();
        if find {
            assert_eq!(resulting_basic.zone, Zone::Battlefield);
            assert!(resulting_basic.tapped);
            assert_ne!(resulting_basic.reference(), basic);
        } else {
            assert_eq!(resulting_basic.zone, Zone::Library);
            assert_eq!(resulting_basic.reference(), basic);
        }
        assert!(scheduler::stack(&restored.state).is_empty());
        rejected(&mut restored, &reply, ErrorCode::StaleRevision);
    }
}

#[test]
#[ignore = "requires real Evolving Wilds and Wayfarer's Bauble in NP_NATIVE_GAME_PACK_V4"]
fn actual_sacrificed_search_abilities_resolve_once_from_the_paid_old_source() {
    let catalog = pack();
    for (name, generic_cost) in [("Evolving Wilds", 0), ("Wayfarer's Bauble", 2)] {
        let mut game = fixture(
            &catalog,
            &[
                ("Island", Zone::Library),
                ("Forest", Zone::Battlefield),
                ("Mountain", Zone::Battlefield),
                (name, Zone::Battlefield),
            ],
        );
        let source = existing(&game, &catalog, Zone::Battlefield, name);
        let land = existing(&game, &catalog, Zone::Library, "Island");
        if generic_cost > 0 {
            let green = existing(&game, &catalog, Zone::Battlefield, "Forest");
            let red = existing(&game, &catalog, Zone::Battlefield, "Mountain");
            tap(&mut game, green);
            tap(&mut game, red);
        }
        let activation = command(
            &game,
            A,
            |action| matches!(action, Action::Activate { source: object,.. } if *object == source),
            vec![],
        );
        game.submit(&activation).unwrap();
        let stack = scheduler::stack(&game.state);
        assert_eq!(stack.len(), 1);
        assert_eq!(stack[0].object.source, Some(source));
        assert_eq!(
            stack[0]
                .paid_cost
                .as_ref()
                .unwrap()
                .source_payment
                .as_ref()
                .unwrap()
                .object,
            source
        );
        assert_eq!(game.state.card(source.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(game.state.card(land.id).unwrap().zone, Zone::Library);
        pass_round(&mut game);
        let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let reply = command(
            &restored,
            A,
            |action| *action == Action::Choose,
            vec![answers("search_cards", &[land])],
        );
        let result = restored.submit(&reply).unwrap();
        assert_eq!(
            result
                .events
                .iter()
                .filter(|event| matches!(
                    event.kind,
                    EventKind::LibraryAction {
                        actor: A,
                        owner: A,
                        action: LibraryActionKind::Search {
                            searched: true,
                            moved: 1,
                            shuffled: true,
                        }
                    }
                ))
                .count(),
            1
        );
        assert_eq!(
            restored.state.card(source.id).unwrap().zone,
            Zone::Graveyard
        );
        let arrival = restored.state.card(land.id).unwrap();
        assert_ne!(arrival.reference(), land);
        assert_eq!(arrival.zone, Zone::Battlefield);
        assert!(arrival.tapped);
        assert!(scheduler::stack(&restored.state).is_empty());
    }
}

#[test]
#[ignore = "requires real Preordain and Rampant Growth in NP_NATIVE_GAME_PACK_V4"]
fn actual_short_private_scry_and_empty_search_preserve_requested_bounds() {
    let catalog = pack();
    let mut short = fixture(
        &catalog,
        &[
            ("Forest", Zone::Library),
            ("Island", Zone::Battlefield),
            ("Preordain", Zone::Hand),
        ],
    );
    let sole = existing(&short, &catalog, Zone::Library, "Forest");
    let mana = existing(&short, &catalog, Zone::Battlefield, "Island");
    tap(&mut short, mana);
    cast_and_resolve(&mut short);
    assert!(short.state.library_known_to(A, sole));
    assert!(!short.state.library_known_to(B, sole));
    let pick = |action: &Action| *action == Action::Choose;
    let reply = command(&short, A, pick, vec![answers("scry_top", &[sole])]);
    let result = short.submit(&reply).unwrap();
    assert!(result.events.iter().any(|event| matches!(
        event.kind,
        EventKind::LibraryAction {
            actor: A,
            owner: A,
            action: LibraryActionKind::Scry {
                requested: 2,
                looked: 1,
                bottom: 0,
            }
        }
    )));
    assert_eq!(short.state.card(sole.id).unwrap().zone, Zone::Hand);
    assert!(!short.state.library_known_to(A, sole));

    let mut empty = fixture(
        &catalog,
        &[
            ("Forest", Zone::Battlefield),
            ("Mountain", Zone::Battlefield),
            ("Rampant Growth", Zone::Hand),
        ],
    );
    let green = existing(&empty, &catalog, Zone::Battlefield, "Forest");
    let red = existing(&empty, &catalog, Zone::Battlefield, "Mountain");
    tap(&mut empty, green);
    tap(&mut empty, red);
    cast_and_resolve(&mut empty);
    let decision = empty.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| pick(&offer.action))
        .unwrap();
    assert_eq!(offer.choices.len(), 1);
    assert_eq!((offer.choices[0].min, offer.choices[0].max), (0, 0));
    assert!(offer.choices[0].options.is_empty());
    let reply = command(&empty, A, pick, vec![answers("search_cards", &[])]);
    let result = empty.submit(&reply).unwrap();
    assert!(result.events.iter().any(|event| matches!(
        event.kind,
        EventKind::LibraryAction {
            actor: A,
            owner: A,
            action: LibraryActionKind::Search {
                searched: true,
                moved: 0,
                shuffled: true,
            }
        }
    )));
    assert!(scheduler::stack(&empty.state).is_empty());
}
