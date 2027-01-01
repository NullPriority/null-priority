use super::*;
use _np_rules_native::game::scheduler::stack;
use _np_rules_native::game::state::ObjectRef;

fn named(game: &Game, catalog: &Catalog, owner: SeatId, name: &str) -> Vec<ObjectRef> {
    game.trusted_state()
        .battlefield()
        .filter(|card| {
            card.controller == owner
                && catalog
                    .card(&card.definition)
                    .is_some_and(|def| def.name == name)
        })
        .map(|card| card.reference())
        .collect()
}
fn tap_lands(game: &mut Game, catalog: &Catalog, seat: SeatId, name: &str) {
    for land in named(game, catalog, seat, name) {
        assert_eq!(game.decision_owner(), Some(seat));
        run(
            game,
            |a| matches!(a,Action::Activate{source,..} if *source==land),
        );
    }
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6 with the untapped ward source"]
fn untapped_ward_protects_other_controlled_legends_but_not_the_source() {
    let (a, b) = (SeatId(0), SeatId(1));
    for (target, expected) in [
        ("Isamaru, Hound of Konda", 2),
        ("K-9, Mark I", 1),
        ("Grizzly Bears", 1),
    ] {
        let (catalog, mut game) = packed_game(
            "NP_NATIVE_GAME_PACK_V6",
            "untapped-ward",
            &[
                ("K-9, Mark I", a, Zone::Hand),
                ("Island", a, Zone::Battlefield),
                ("Isamaru, Hound of Konda", a, Zone::Battlefield),
                ("Grizzly Bears", a, Zone::Battlefield),
                ("Mountain", b, Zone::Battlefield),
                ("Lightning Bolt", b, Zone::Hand),
                ("Island", a, Zone::Library),
                ("Mountain", b, Zone::Library),
            ],
            2,
            a,
            GameConfig::default(),
        );
        tap_lands(&mut game, &catalog, a, "Island");
        cast_named(&mut game, a, "K-9, Mark I", None);
        pass_round(&mut game, [a, b]);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let object = named(&game, &catalog, a, target)[0];
        run(&mut game, |a| *a == Action::Pass);
        tap_lands(&mut game, &catalog, b, "Mountain");
        cast_named(
            &mut game,
            b,
            "Lightning Bolt",
            Some(Target::Object { object }),
        );
        let restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        assert_eq!(stack(restored.trusted_state()).len(), expected);
        if expected == 2 {
            let trigger = stack(restored.trusted_state()).last().unwrap();
            assert_eq!(trigger.object.controller, a);
            assert_eq!(trigger.object.source, Some(object));
        }
    }
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6 with the granted Boar death trigger"]
fn created_boar_death_produces_one_usable_food_after_restore() {
    let (a, b) = (SeatId(0), SeatId(1));
    let mut cards = vec![
        ("Wolf's Quarry", a, Zone::Hand),
        ("Mountain", b, Zone::Battlefield),
        ("Lightning Bolt", b, Zone::Hand),
        ("Forest", a, Zone::Library),
        ("Mountain", b, Zone::Library),
    ];
    cards.extend(std::iter::repeat_n(("Forest", a, Zone::Battlefield), 8));
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V6",
        "boar-food",
        &cards,
        2,
        a,
        GameConfig::default(),
    );
    tap_lands(&mut game, &catalog, a, "Forest");
    cast_named(&mut game, a, "Wolf's Quarry", None);
    pass_round(&mut game, [a, b]);
    let subtype = |game: &Game, kind: &str| {
        game.trusted_state()
            .battlefield()
            .filter(|card| {
                card.controller == a
                    && catalog.token(&card.definition).is_some_and(|def| {
                        def.subtypes.iter().any(|s| s.eq_ignore_ascii_case(kind))
                    })
            })
            .map(|card| card.reference())
            .collect::<Vec<_>>()
    };
    let boars = subtype(&game, "boar");
    assert_eq!(boars.len(), 3);
    assert!(subtype(&game, "food").is_empty());
    run(&mut game, |a| *a == Action::Pass);
    tap_lands(&mut game, &catalog, b, "Mountain");
    cast_named(
        &mut game,
        b,
        "Lightning Bolt",
        Some(Target::Object { object: boars[0] }),
    );
    pass_round(&mut game, [b, a]);
    assert_eq!(subtype(&game, "boar").len(), 2);
    assert_eq!(stack(game.trusted_state()).len(), 1);
    assert!(subtype(&game, "food").is_empty());
    let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    for seat in [a, b] {
        assert_eq!(
            pass_round(&mut game, [seat]).events,
            pass_round(&mut restored, [seat]).events
        );
    }
    let food = subtype(&game, "food");
    assert_eq!(food.len(), 1);
    assert_eq!(food, subtype(&restored, "food"));
    let life = game.trusted_state().player(a).unwrap().life;
    run(
        &mut game,
        |a| matches!(a,Action::Activate{source,..}if *source==food[0]),
    );
    assert!(subtype(&game, "food").is_empty());
    pass_round(&mut game, [a, b]);
    assert_eq!(game.trusted_state().player(a).unwrap().life, life + 3);
    Game::restore(catalog.clone(), game.snapshot()).unwrap();
}
