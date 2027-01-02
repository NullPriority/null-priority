//! Real M2.3 private and target-result controls for the grouped gate.

#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::stateful_tests::{
    A, B, cast, command, fixture_card, game, named_option, object, pass_round, rejected, tap,
};
use crate::game::Game;
use crate::game::artifacts::Catalog;
use crate::game::events::EventKind;
use crate::game::state::{ObjectRef, Zone};
use crate::game::wire::{Action, ChoiceInput, ChoiceValue, ErrorCode, Selection, Target, Viewer};
use std::sync::Arc;

fn pack() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("exact M2.3 real fixture pack");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

fn choose_cards(game: &Game, cards: &[ObjectRef]) -> crate::game::wire::Command {
    command(
        game,
        A,
        |action| *action == Action::Choose,
        Selection {
            choices: vec![ChoiceInput {
                slot: "selection_cards".into(),
                values: cards
                    .iter()
                    .copied()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            }],
        },
    )
}

fn observed_shuffles(game: &Game, seat: crate::game::state::SeatId) -> usize {
    crate::game::events::events_after(&game.state, crate::game::events::EventId(0))
        .iter()
        .filter(|event| matches!(event.kind, EventKind::LibraryShuffled { owner } if owner == seat))
        .count()
}

#[test]
#[ignore = "requires the exact native spell-ledger field witness"]
fn current_spell_name_ledger_separates_casts_and_held_resolutions() {
    use crate::game::scheduler;

    let path = std::env::var_os("NP_NATIVE_SPELL_LEDGER_PACK_V6")
        .expect("exact V6 spell-ledger field pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let mut fixtures = vec![
        fixture_card(&catalog, "Ponder", A, A, Zone::Hand),
        fixture_card(&catalog, "Ponder", A, A, Zone::Hand),
        fixture_card(&catalog, "Island", A, A, Zone::Battlefield),
        fixture_card(&catalog, "Island", A, A, Zone::Battlefield),
    ];
    fixtures.extend((0..4).map(|_| fixture_card(&catalog, "Island", A, A, Zone::Library)));
    let mut game = game(&catalog, 2, fixtures);
    let lands: Vec<_> = game.state.objects_in(A, Zone::Battlefield).iter()
        .map(|id| game.state.card(*id).unwrap().reference())
        .collect();

    for (index, land) in lands.into_iter().enumerate() {
        let ponder = object(&game, &catalog, A, Zone::Hand, "Ponder");
        tap(&mut game, A, land);
        cast(&mut game, A, ponder, None);
        let stack = scheduler::stack(&game.state).last().unwrap().id;
        let ledger = game.state.spell_name_ledger().unwrap();
        assert_eq!(ledger.casts_of(A, "Ponder"), Some(index as u32 + 1));
        assert_eq!(ledger.casts_of(B, "Ponder"), Some(0));
        assert!(ledger.resolving(stack).is_none());

        pass_round(&mut game);
        let fact = game.state.spell_name_ledger().unwrap().resolving(stack).unwrap();
        assert_eq!(fact.first_named_resolution(), index == 0);
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let held = game.snapshot();
        let mut invalid = serde_json::to_value(&held).unwrap();
        invalid["state"]["spell_name_ledger"]["pending"][stack.0.to_string()]
            ["first_named_resolution"] = serde_json::Value::Bool(index != 0);
        assert!(Game::restore(catalog.clone(), serde_json::from_value(invalid).unwrap()).is_err());
        game = Game::restore(catalog.clone(), held).unwrap();
        let top = game.state.scry_candidates(A, 3).unwrap();
        let reorder = choose_cards(&game, &top);
        game.submit(&reorder).unwrap();
        assert!(game.state.spell_name_ledger().unwrap().resolving(stack).is_some());
        let decline = command(
            &game,
            A,
            |action| *action == Action::Choose,
            named_option("optional_effect", "decline"),
        );
        game.submit(&decline).unwrap();
        let ledger = game.state.spell_name_ledger().unwrap();
        assert!(ledger.resolving(stack).is_none());
        assert_eq!(ledger.casts_of(A, "Ponder"), Some(index as u32 + 1));
    }
}

#[test]
#[ignore = "requires the exact native spell-ledger field witness"]
fn current_spell_name_ledger_excludes_a_spell_with_no_surviving_target() {
    use super::stateful_tests::pass;
    use crate::game::scheduler::{self, SchedulerEvent};

    let path = std::env::var_os("NP_NATIVE_SPELL_LEDGER_PACK_V6")
        .expect("exact V6 spell-ledger field pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let mut game = game(
        &catalog,
        2,
        vec![
            fixture_card(&catalog, "Unsummon", A, A, Zone::Hand),
            fixture_card(&catalog, "Unsummon", B, B, Zone::Hand),
            fixture_card(&catalog, "Island", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Island", B, B, Zone::Battlefield),
            fixture_card(&catalog, "Grizzly Bears", B, B, Zone::Battlefield),
        ],
    );
    let bear = object(&game, &catalog, B, Zone::Battlefield, "Grizzly Bears");
    let a_island = object(&game, &catalog, A, Zone::Battlefield, "Island");
    let a_spell = object(&game, &catalog, A, Zone::Hand, "Unsummon");
    tap(&mut game, A, a_island);
    cast(&mut game, A, a_spell, Some(Target::Object { object: bear }));
    let first_stack = scheduler::stack(&game.state).last().unwrap().id;
    if game.decision_owner() == Some(A) {
        pass(&mut game);
    }
    let b_island = object(&game, &catalog, B, Zone::Battlefield, "Island");
    let b_spell = object(&game, &catalog, B, Zone::Hand, "Unsummon");
    tap(&mut game, B, b_island);
    cast(&mut game, B, b_spell, Some(Target::Object { object: bear }));
    pass_round(&mut game);
    assert!(game.state.object(bear).is_err());

    let result = pass_round(&mut game);
    assert!(result.events.iter().any(|row| matches!(
        row.kind,
        EventKind::Scheduler(SchedulerEvent::StackFizzled { stack }) if stack == first_stack
    )));
    let ledger = game.state.spell_name_ledger().unwrap();
    assert_eq!(ledger.casts_of(A, "Unsummon"), Some(1));
    assert_eq!(ledger.casts_of(B, "Unsummon"), Some(1));
    assert!(!ledger.has_resolved(A, "Unsummon"));
    assert!(ledger.has_resolved(B, "Unsummon"));
}

#[test]
#[ignore = "requires real Ponder in the exact M2.3 pack"]
fn real_ponder_retains_order_before_authorized_shuffle_decline_and_draws_once() {
    let catalog = pack();
    let mut game = game(
        &catalog,
        2,
        vec![
            fixture_card(&catalog, "Forest", A, A, Zone::Library),
            fixture_card(&catalog, "Mountain", A, A, Zone::Library),
            fixture_card(&catalog, "Plains", A, A, Zone::Library),
            fixture_card(&catalog, "Island", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Ponder", A, A, Zone::Hand),
        ],
    );
    let forest = object(&game, &catalog, A, Zone::Library, "Forest");
    let mountain = object(&game, &catalog, A, Zone::Library, "Mountain");
    let plains = object(&game, &catalog, A, Zone::Library, "Plains");
    let island = object(&game, &catalog, A, Zone::Battlefield, "Island");
    let ponder = object(&game, &catalog, A, Zone::Hand, "Ponder");
    tap(&mut game, A, island);
    cast(&mut game, A, ponder, None);
    pass_round(&mut game);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    assert!(game.state.objects_in(A, Zone::Hand).is_empty());
    let invalid_order = choose_cards(&game, &[mountain, mountain, forest]);
    assert_eq!(
        rejected(&mut game, &invalid_order).code,
        ErrorCode::InvalidSelection
    );
    let reorder = choose_cards(&game, &[mountain, plains, forest]);
    let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    restored.submit(&reorder).unwrap();
    assert!(restored.state.objects_in(A, Zone::Hand).is_empty());
    assert_eq!(restored.state.top_of_library(A), Some(mountain));
    let held = restored.snapshot();
    let mut restored = Game::restore(catalog.clone(), held).unwrap();
    let decline = command(
        &restored,
        A,
        |action| *action == Action::Choose,
        named_option("optional_effect", "decline"),
    );
    let after = restored.submit(&decline).unwrap();
    assert_eq!(
        after
            .events
            .iter()
            .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: A, .. }))
            .count(),
        1
    );
    assert_eq!(restored.state.card(mountain.id).unwrap().zone, Zone::Hand);
    assert_eq!(restored.state.top_of_library(A), Some(plains));
}

#[test]
#[ignore = "requires real Ponder in the exact M2.3 pack"]
fn real_ponder_four_seat_retains_order_before_shuffle_decline_and_draws_once() {
    use crate::game::state::SeatId;

    const C: SeatId = SeatId(2);
    const D: SeatId = SeatId(3);

    let catalog = pack();
    let mut game = game(
        &catalog,
        4,
        vec![
            fixture_card(&catalog, "Forest", A, A, Zone::Library),
            fixture_card(&catalog, "Mountain", A, A, Zone::Library),
            fixture_card(&catalog, "Plains", A, A, Zone::Library),
            fixture_card(&catalog, "Island", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Ponder", A, A, Zone::Hand),
        ],
    );
    let forest = object(&game, &catalog, A, Zone::Library, "Forest");
    let mountain = object(&game, &catalog, A, Zone::Library, "Mountain");
    let plains = object(&game, &catalog, A, Zone::Library, "Plains");
    let island = object(&game, &catalog, A, Zone::Battlefield, "Island");
    let ponder = object(&game, &catalog, A, Zone::Hand, "Ponder");
    tap(&mut game, A, island);
    cast(&mut game, A, ponder, None);
    pass_round(&mut game);

    for viewer in [
        Viewer::Seat(B),
        Viewer::Seat(C),
        Viewer::Seat(D),
        Viewer::Spectator,
    ] {
        let obs = game.observe(viewer).unwrap();
        assert!(obs.decision.is_none());
        for hidden in [forest, mountain, plains] {
            assert!(obs.visible_card(hidden).is_none());
        }
    }
    assert!(game.state.objects_in(A, Zone::Hand).is_empty());

    let reorder = choose_cards(&game, &[mountain, plains, forest]);
    let mut foreign = reorder.clone();
    foreign.pilot = B;
    assert_eq!(rejected(&mut game, &foreign).code, ErrorCode::ForeignPilot);
    let invalid_order = choose_cards(&game, &[mountain, mountain, forest]);
    assert_eq!(
        rejected(&mut game, &invalid_order).code,
        ErrorCode::InvalidSelection
    );

    let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    restored.submit(&reorder).unwrap();
    assert!(restored.state.objects_in(A, Zone::Hand).is_empty());
    assert_eq!(restored.state.top_of_library(A), Some(mountain));
    let held = restored.snapshot();
    let mut restored = Game::restore(catalog.clone(), held).unwrap();
    let decline = command(
        &restored,
        A,
        |action| *action == Action::Choose,
        named_option("optional_effect", "decline"),
    );
    let after = restored.submit(&decline).unwrap();
    assert_eq!(
        after
            .events
            .iter()
            .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: A, .. }))
            .count(),
        1
    );
    assert_eq!(restored.state.card(mountain.id).unwrap().zone, Zone::Hand);
    assert_eq!(restored.state.top_of_library(A), Some(plains));
}

#[test]
#[ignore = "requires real Faithless Looting in the exact M2.3 pack"]
fn real_effect_discard_uses_only_its_current_private_hand_after_draw() {
    let catalog = pack();
    let mut game = game(
        &catalog,
        2,
        vec![
            fixture_card(&catalog, "Forest", A, A, Zone::Library),
            fixture_card(&catalog, "Island", A, A, Zone::Library),
            fixture_card(&catalog, "Mountain", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Giant Growth", A, A, Zone::Hand),
            fixture_card(&catalog, "Faithless Looting", A, A, Zone::Hand),
        ],
    );
    let mountain = object(&game, &catalog, A, Zone::Battlefield, "Mountain");
    let looting = object(&game, &catalog, A, Zone::Hand, "Faithless Looting");
    tap(&mut game, A, mountain);
    cast(&mut game, A, looting, None);
    let draws = pass_round(&mut game);
    assert_eq!(
        draws
            .events
            .iter()
            .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: A, .. }))
            .count(),
        2
    );
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let island = object(&game, &catalog, A, Zone::Hand, "Island");
    let growth = object(&game, &catalog, A, Zone::Hand, "Giant Growth");
    let bad = choose_cards(&game, &[island, island]);
    assert_eq!(rejected(&mut game, &bad).code, ErrorCode::InvalidSelection);
    let good = choose_cards(&game, &[island, growth]);
    let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    restored.submit(&good).unwrap();
    assert_eq!(
        restored.state.card(island.id).unwrap().zone,
        Zone::Graveyard
    );
    assert_eq!(
        restored.state.card(growth.id).unwrap().zone,
        Zone::Graveyard
    );
    assert!(restored.state.object(island).is_err());
    assert!(restored.state.object(growth).is_err());
    assert_eq!(restored.state.objects_in(A, Zone::Hand).len(), 1);
    assert!(crate::game::scheduler::stack(&restored.state).is_empty());
}

#[test]
#[ignore = "requires real Introduction to Annihilation in the exact M2.3 pack"]
fn real_introduction_draw_belongs_to_the_departed_controller_even_when_owner_differs() {
    let catalog = pack();
    let mut cards = vec![
        fixture_card(&catalog, "Sol Ring", A, B, Zone::Battlefield),
        fixture_card(&catalog, "Forest", B, B, Zone::Library),
        fixture_card(&catalog, "Island", A, A, Zone::Library),
        fixture_card(&catalog, "Introduction to Annihilation", A, A, Zone::Hand),
    ];
    for _ in 0..5 {
        cards.push(fixture_card(&catalog, "Mountain", A, A, Zone::Battlefield));
    }
    let mut game = game(&catalog, 2, cards);
    let mana: Vec<_> = game
        .state
        .objects_in(A, Zone::Battlefield)
        .iter()
        .map(|id| game.state.card(*id).unwrap().reference())
        .collect();
    for source in mana {
        tap(&mut game, A, source);
    }
    let exile = object(
        &game,
        &catalog,
        A,
        Zone::Hand,
        "Introduction to Annihilation",
    );
    let ring = object(&game, &catalog, B, Zone::Battlefield, "Sol Ring");
    cast(&mut game, A, exile, Some(Target::Object { object: ring }));
    let result = pass_round(&mut game);
    assert_eq!(game.state.card(ring.id).unwrap().zone, Zone::Exile);
    assert!(game.state.object(ring).is_err());
    assert!(game.state.objects_in(A, Zone::Hand).is_empty());
    assert_eq!(game.state.objects_in(B, Zone::Hand).len(), 1);
    assert_eq!(
        result
            .events
            .iter()
            .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: B, .. }))
            .count(),
        1
    );
}

#[test]
#[ignore = "requires real Chaos Warp and Glaring Aegis in the exact V5 pack"]
fn real_chaos_warp_reveals_once_and_only_enters_an_aura_with_a_legal_host() {
    use crate::game::state::AttachmentTarget;

    let catalog = pack();
    for host_exists in [false, true] {
        let mut cards = vec![
            fixture_card(&catalog, "Sol Ring", B, A, Zone::Battlefield),
            fixture_card(&catalog, "Glaring Aegis", B, B, Zone::Library),
            fixture_card(&catalog, "Chaos Warp", A, A, Zone::Hand),
        ];
        if host_exists {
            cards.push(fixture_card(
                &catalog,
                "Grizzly Bears",
                B,
                B,
                Zone::Battlefield,
            ));
        }
        for _ in 0..3 {
            cards.push(fixture_card(&catalog, "Mountain", A, A, Zone::Battlefield));
        }
        let mut game = game(&catalog, 2, cards);
        let warp = object(&game, &catalog, A, Zone::Hand, "Chaos Warp");
        let target = object(&game, &catalog, A, Zone::Battlefield, "Sol Ring");
        let aura = object(&game, &catalog, B, Zone::Library, "Glaring Aegis");
        let lands: Vec<_> = game
            .state
            .objects_in(A, Zone::Battlefield)
            .iter()
            .filter(|&&id| id != target.id)
            .map(|id| game.state.card(*id).unwrap().reference())
            .collect();
        for land in lands {
            tap(&mut game, A, land);
        }
        cast(&mut game, A, warp, Some(Target::Object { object: target }));
        let reveal = pass_round(&mut game);
        assert_eq!(
            reveal
                .events
                .iter()
                .filter(|event| matches!(event.kind, EventKind::LibraryShuffled { owner: B }))
                .count(),
            1
        );
        assert_eq!(
            reveal
                .events
                .iter()
                .filter(|event| matches!(event.kind,
                    EventKind::LibraryTopRevealed { owner: B, object, .. } if object.id == aura.id
                ))
                .count(),
            1
        );
        assert_eq!(observed_shuffles(&game, B), 1);
        assert_eq!(observed_shuffles(&game, A), 0);
        let revealed = game.state.card(aura.id).unwrap().reference();
        assert!(game.state.library_top_is_revealed(revealed));
        if host_exists {
            let host = object(&game, &catalog, B, Zone::Battlefield, "Grizzly Bears");
            let nomination = command(
                &game,
                B,
                |action| *action == Action::Choose,
                Selection {
                    choices: vec![ChoiceInput {
                        slot: "selection_cards".into(),
                        values: vec![ChoiceValue::Target {
                            target: Target::Object { object: host },
                        }],
                    }],
                },
            );
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let arrival = restored.submit(&nomination).unwrap();
            assert!(!arrival.events.iter().any(|event| matches!(
                event.kind,
                EventKind::LibraryTopRevealed { .. } | EventKind::LibraryShuffled { .. }
            )));
            let current = restored.state.card(aura.id).unwrap();
            assert_eq!(current.zone, Zone::Battlefield);
            assert_eq!(current.attached_to, Some(AttachmentTarget::Object(host)));
            assert_eq!(observed_shuffles(&restored, B), 1);
        } else {
            assert_eq!(game.state.top_of_library(B), Some(revealed));
            assert_eq!(game.state.card(aura.id).unwrap().zone, Zone::Library);
            assert!(crate::game::scheduler::stack(&game.state).is_empty());
        }
    }
}

#[test]
#[ignore = "requires real Chaos Warp, Krenko, and Opt in the exact V5 pack"]
fn real_chaos_warp_then_draw_preserves_exact_commander_replacement_and_draw_result() {
    use super::stateful_tests::pass;

    let catalog = pack();
    let mut commander = fixture_card(
        &catalog,
        "Krenko, Tin Street Kingpin",
        B,
        A,
        Zone::Battlefield,
    );
    commander.commander = true;
    let mut cards = vec![
        commander,
        fixture_card(&catalog, "Unsummon", B, B, Zone::Library),
        fixture_card(&catalog, "Island", B, B, Zone::Battlefield),
        fixture_card(&catalog, "Opt", B, B, Zone::Hand),
        fixture_card(&catalog, "Chaos Warp", A, A, Zone::Hand),
    ];
    for _ in 0..3 {
        cards.push(fixture_card(&catalog, "Mountain", A, A, Zone::Battlefield));
    }
    let mut game = game(&catalog, 2, cards);
    let k = object(
        &game,
        &catalog,
        A,
        Zone::Battlefield,
        "Krenko, Tin Street Kingpin",
    );
    let warp = object(&game, &catalog, A, Zone::Hand, "Chaos Warp");
    let lands: Vec<_> = game
        .state
        .objects_in(A, Zone::Battlefield)
        .iter()
        .filter(|&&id| id != k.id)
        .map(|id| game.state.card(*id).unwrap().reference())
        .collect();
    for land in lands {
        tap(&mut game, A, land);
    }
    cast(&mut game, A, warp, Some(Target::Object { object: k }));
    pass_round(&mut game);
    let tuck = command(
        &game,
        B,
        |action| *action == Action::Choose,
        named_option("replacement", "normal"),
    );
    let after_warp = game.submit(&tuck).unwrap();
    assert_eq!(game.state.card(k.id).unwrap().zone, Zone::Library);
    assert!(
        after_warp
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::LibraryTopRevealed { owner: B, .. }))
    );
    if game.decision_owner() != Some(B) {
        pass(&mut game);
    }
    let opt = object(&game, &catalog, B, Zone::Hand, "Opt");
    let island = object(&game, &catalog, B, Zone::Battlefield, "Island");
    tap(&mut game, B, island);
    cast(&mut game, B, opt, None);
    pass_round(&mut game);
    let revealed = object(&game, &catalog, B, Zone::Library, "Unsummon");
    let bottom = command(
        &game,
        B,
        |action| *action == Action::Choose,
        Selection {
            choices: vec![ChoiceInput {
                slot: "scry_bottom".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: revealed },
                }],
            }],
        },
    );
    let held = game.submit(&bottom).unwrap();
    assert!(
        !held
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::CardDrawn { .. }))
    );
    assert_eq!(game.state.card(k.id).unwrap().zone, Zone::Library);
    for (choice, destination, amount) in [("normal", Zone::Hand, 1), ("command", Zone::Command, 0)]
    {
        let mut fork = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let answer = command(
            &fork,
            B,
            |action| *action == Action::Choose,
            named_option("replacement", choice),
        );
        let result = fork.submit(&answer).unwrap();
        assert_eq!(fork.state.card(k.id).unwrap().zone, destination);
        assert_eq!(
            result
                .events
                .iter()
                .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: B, .. }))
                .count(),
            amount
        );
        assert_eq!(observed_shuffles(&fork, B), 1);
        assert_eq!(rejected(&mut fork, &answer).code, ErrorCode::StaleRevision);
    }
}

#[test]
#[ignore = "requires actual Solemn Simulacrum in the exact V5 pack"]
fn real_optional_search_decline_never_searches_and_selected_child_restores_once() {
    let catalog = pack();
    let mut cards = vec![
        fixture_card(&catalog, "Forest", A, A, Zone::Library),
        fixture_card(&catalog, "Solemn Simulacrum", A, A, Zone::Hand),
    ];
    for _ in 0..4 {
        cards.push(fixture_card(&catalog, "Mountain", A, A, Zone::Battlefield));
    }
    let mut game = game(&catalog, 2, cards);
    let lands: Vec<_> = game
        .state
        .objects_in(A, Zone::Battlefield)
        .iter()
        .map(|id| game.state.card(*id).unwrap().reference())
        .collect();
    for land in lands {
        tap(&mut game, A, land);
    }
    let solemn = object(&game, &catalog, A, Zone::Hand, "Solemn Simulacrum");
    let land = object(&game, &catalog, A, Zone::Library, "Forest");
    cast(&mut game, A, solemn, None);
    pass_round(&mut game);
    pass_round(&mut game);
    let held = game.snapshot();
    for apply in [false, true] {
        let mut fork = Game::restore(catalog.clone(), held.clone()).unwrap();
        let decision = command(
            &fork,
            A,
            |action| *action == Action::Choose,
            named_option("optional_effect", if apply { "apply" } else { "decline" }),
        );
        let result = fork.submit(&decision).unwrap();
        assert!(!result.events.iter().any(|event| matches!(
            event.kind,
            EventKind::LibraryShuffled { .. } | EventKind::LibraryAction { .. }
        )));
        assert_eq!(observed_shuffles(&fork, A), 0);
        assert_eq!(fork.state.card(land.id).unwrap().zone, Zone::Library);
        if apply {
            let search = command(
                &fork,
                A,
                |action| *action == Action::Choose,
                Selection {
                    choices: vec![ChoiceInput {
                        slot: "search_cards".into(),
                        values: vec![ChoiceValue::Target {
                            target: Target::Object { object: land },
                        }],
                    }],
                },
            );
            let mut resumed = Game::restore(catalog.clone(), fork.snapshot()).unwrap();
            let result = resumed.submit(&search).unwrap();
            let current = resumed.state.card(land.id).unwrap();
            assert_eq!(current.zone, Zone::Battlefield);
            assert!(current.tapped);
            assert_eq!(
                result
                    .events
                    .iter()
                    .filter(|event| matches!(
                        event.kind,
                        EventKind::LibraryAction {
                            actor: A,
                            owner: A,
                            action: crate::game::events::LibraryActionKind::Search {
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
                rejected(&mut resumed, &search).code,
                ErrorCode::StaleRevision
            );
        } else {
            assert!(crate::game::scheduler::stack(&fork.state).is_empty());
        }
    }
}

#[test]
#[ignore = "requires actual Mogg War Marshal and Echo funding in the exact V5 pack"]
fn real_echo_payment_and_decline_use_one_scoped_committed_result() {
    use crate::game::wire::PaymentQuoteRequest;

    let catalog = pack();
    let mut game = game(
        &catalog,
        2,
        vec![
            fixture_card(&catalog, "Mountain", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Mountain", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Forest", A, A, Zone::Library),
            fixture_card(&catalog, "Forest", B, B, Zone::Library),
            fixture_card(&catalog, "Mogg War Marshal", A, A, Zone::Hand),
        ],
    );
    let lands: Vec<_> = game
        .state
        .objects_in(A, Zone::Battlefield)
        .iter()
        .map(|id| game.state.card(*id).unwrap().reference())
        .collect();
    for land in lands {
        tap(&mut game, A, land);
    }
    let marshal = object(&game, &catalog, A, Zone::Hand, "Mogg War Marshal");
    cast(&mut game, A, marshal, None);
    let mut at_echo = false;
    for _ in 0..96 {
        let actor = game
            .decision_owner()
            .expect("real next turn or payment priority");
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        if decision.offers.iter().any(|offer| {
            offer
                .choices
                .iter()
                .any(|slot| slot.id == "resolution_payment")
        }) {
            assert_eq!(actor, A);
            at_echo = true;
            break;
        }
        let next = command(
            &game,
            actor,
            |action| {
                matches!(
                    action,
                    Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers
                )
            },
            Selection::default(),
        );
        game.submit(&next).unwrap();
    }
    assert!(at_echo);
    let current = game.state.card(marshal.id).unwrap().reference();
    let held = game.snapshot();
    for pay in [true, false] {
        let mut fork = Game::restore(catalog.clone(), held.clone()).unwrap();
        let selected = command(
            &fork,
            A,
            |action| *action == Action::Choose,
            named_option("resolution_payment", if pay { "pay" } else { "decline" }),
        );
        let quote = fork
            .quote_payment(
                Viewer::Seat(A),
                &PaymentQuoteRequest {
                    expected_revision: selected.expected_revision,
                    decision_id: selected.decision_id,
                    offer_id: selected.offer_id,
                    prefix: selected.selection.clone(),
                },
            )
            .unwrap();
        assert!(quote.can_finish);
        let result = fork.submit(&selected).unwrap();
        let receipts = result
            .events
            .iter()
            .filter(|event| matches!(event.kind, EventKind::ResolutionManaPaid { .. }))
            .count();
        assert_eq!(receipts, usize::from(pay));
        if pay {
            assert_eq!(fork.state.object(current).unwrap().zone, Zone::Battlefield);
        } else {
            assert_eq!(fork.state.card(current.id).unwrap().zone, Zone::Graveyard);
            assert!(fork.state.object(current).is_err());
        }
        assert_eq!(
            rejected(&mut fork, &selected).code,
            ErrorCode::StaleRevision
        );
    }
}

#[test]
#[ignore = "requires exact V5 Mogg War Marshal and Legion Warboss"]
fn echo_and_mentor_reject_the_nearest_wrong_occurrence_and_result() {
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::artifacts::{AbilityKind, CounterKind, Operation, TriggerEvent};
    use crate::game::events::{StepPlayer, Timing};
    use crate::game::scheduler::Step;

    let catalog = pack();
    let echo_card = catalog
        .cards()
        .find(|card| card.name == "Mogg War Marshal")
        .unwrap();
    let original = echo_card
        .abilities
        .iter()
        .find(|ability| matches!(ability.instructions.as_slice(), [Operation::Echo { .. }]))
        .unwrap();
    super::validate_ability_operations(&catalog, original).unwrap();
    let mut wrong = original.clone();
    let AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    } = &mut wrong.kind
    else {
        panic!("fixture Echo lacks its admitted subscription");
    };
    subscription.timing = Timing::Step {
        step: Step::Upkeep,
        player: StepPlayer::Controller(PlayerRelation::Controller),
        only_first_postcombat_main: false,
    };
    assert_eq!(
        super::validate_ability_operations(&catalog, &wrong)
            .unwrap_err()
            .code,
        ErrorCode::InvalidArtifact
    );

    let mentor_card = catalog
        .cards()
        .find(|card| card.name == "Legion Warboss")
        .unwrap();
    let mentor = mentor_card
        .abilities
        .iter()
        .find(|ability| {
            matches!(
                ability.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SelfAttacked
                }
            )
        })
        .unwrap();
    super::validate_ability_operations(&catalog, mentor).unwrap();
    let mut wrong = mentor.clone();
    wrong.kind = AbilityKind::Triggered {
        event: TriggerEvent::SelfEnteredBattlefield,
    };
    assert_eq!(
        super::validate_ability_operations(&catalog, &wrong)
            .unwrap_err()
            .code,
        ErrorCode::InvalidArtifact
    );
    let mut wrong = mentor.clone();
    wrong.instructions[0] = Operation::AddCounters {
        target: 0,
        kind: CounterKind::PlusOnePlusOne,
        count: 2,
    };
    assert_eq!(
        super::validate_ability_operations(&catalog, &wrong)
            .unwrap_err()
            .code,
        ErrorCode::InvalidArtifact
    );
}

#[test]
#[ignore = "requires actual Growth Spiral and Breeding Pool in the exact V5 pack"]
fn real_private_land_pick_remains_bound_when_its_entry_choice_restores() {
    use serde_json::Value;

    fn change_accepted_subject(value: &mut Value, actual: &Value, substituted: &Value) -> usize {
        match value {
            Value::Array(rows) => rows
                .iter_mut()
                .map(|row| change_accepted_subject(row, actual, substituted))
                .sum(),
            Value::Object(row) => {
                if row.contains_key("decision")
                    && row.contains_key("path")
                    && row.contains_key("stack")
                    && let Some(Value::Array(objects)) = row.get_mut("objects")
                    && objects.as_slice() == [actual.clone()]
                {
                    objects[0] = substituted.clone();
                    return 1;
                }
                row.values_mut()
                    .map(|child| change_accepted_subject(child, actual, substituted))
                    .sum()
            }
            _ => 0,
        }
    }

    let catalog = pack();
    let mut game = game(
        &catalog,
        2,
        vec![
            fixture_card(&catalog, "Island", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Forest", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Forest", A, A, Zone::Hand),
            fixture_card(&catalog, "Breeding Pool", A, A, Zone::Hand),
            fixture_card(&catalog, "Growth Spiral", A, A, Zone::Hand),
            fixture_card(&catalog, "Unsummon", A, A, Zone::Library),
        ],
    );
    let neutral = object(&game, &catalog, A, Zone::Hand, "Forest");
    let pool = object(&game, &catalog, A, Zone::Hand, "Breeding Pool");
    let spiral = object(&game, &catalog, A, Zone::Hand, "Growth Spiral");
    for name in ["Island", "Forest"] {
        let land = object(&game, &catalog, A, Zone::Battlefield, name);
        tap(&mut game, A, land);
    }
    cast(&mut game, A, spiral, None);
    pass_round(&mut game);
    let choose = choose_cards(&game, &[pool]);
    game.submit(&choose).unwrap();
    assert_eq!(game.state.object(pool).unwrap().zone, Zone::Hand);
    assert_eq!(game.state.player(A).unwrap().life, 40);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());

    let held = game.snapshot();
    let mut tampered = serde_json::to_value(&held).unwrap();
    assert_eq!(
        change_accepted_subject(
            &mut tampered,
            &serde_json::to_value(pool).unwrap(),
            &serde_json::to_value(neutral).unwrap(),
        ),
        1
    );
    assert!(Game::restore(catalog.clone(), serde_json::from_value(tampered).unwrap()).is_err());

    for (option, life, tapped) in [("pay_life", 38, false), ("enter_tapped", 40, true)] {
        let mut branch = Game::restore(catalog.clone(), held.clone()).unwrap();
        let response = command(
            &branch,
            A,
            |action| *action == Action::Choose,
            named_option("entry_life", option),
        );
        let result = branch.submit(&response).unwrap();
        let arrival = branch.state.card(pool.id).unwrap();
        assert_eq!(arrival.zone, Zone::Battlefield);
        assert_eq!(arrival.tapped, tapped);
        assert_eq!(branch.state.player(A).unwrap().life, life);
        assert!(branch.state.object(neutral).is_ok());
        assert!(
            !result
                .events
                .iter()
                .any(|event| matches!(event.kind, EventKind::CardDrawn { .. }))
        );
    }
}
