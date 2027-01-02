#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::fixture_ability;
use crate::game::effects::action_permission_rules::ActionPermissionRule;
use crate::game::effects::static_permissions::{
    LibraryTopScope, LibraryTopVisibility, StaticActionPermission,
};

const POWDER: &str = "4e734493-9cb8-4409-8a30-cc15d519a27e";
const CITADEL: &str = "2bd111bb-ce02-414c-b5b7-e0e037d8d96b";

fn permission(card: &mut CardDefinition, rule: ActionPermissionRule) {
    card.abilities.push(fixture_ability(
        format!("{}:permission", card.id),
        AbilityKind::ActionPermissionRule { rule },
        vec![],
        vec![],
    ));
}

#[test]
fn opening_hand_exile_redraw_preserves_the_mulligan_and_replays_exact_draws() {
    use crate::game::state::{DeckSetup, PlayerSetup};
    let mut powder = card(
        POWDER,
        "Serum Powder",
        CardType::Artifact,
        ManaColor::Colorless,
    );
    powder.mana_cost = Some(ManaCost {
        generic: 3,
        colored: [0; 6],
    });
    powder.abilities.push(fixture_ability(
        format!("{POWDER}:mana"),
        AbilityKind::Activated {
            activation: ActivationSpec::from_v1(ManaColor::Colorless),
        },
        vec![],
        vec![],
    ));
    permission(&mut powder, ActionPermissionRule::OpeningHandExileRedraw);
    let mut commander = card(
        ISAMARU,
        "Isamaru, Hound of Konda",
        CardType::Creature,
        ManaColor::White,
    );
    commander.legendary = true;
    let catalog = Arc::new(
        crate::game::artifacts::fixture_catalog_v6(vec![
            powder,
            commander,
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        ])
        .unwrap(),
    );
    let mut decks = [
        PlayerSetup {
            label: "A".into(),
            commanders: vec![ISAMARU.into()],
            library: vec![PLAINS.into(); 99],
        },
        PlayerSetup {
            label: "B".into(),
            commanders: vec![ISAMARU.into()],
            library: vec![PLAINS.into(); 99],
        },
    ];
    decks[0].library[0] = POWDER.into();
    let mut game = (0..96)
        .find_map(|seed| {
            let game = Game::create(
                Arc::clone(&catalog),
                DeckSetup {
                    game_id: "opening-exile-test".into(),
                    players: decks.to_vec(),
                    seed,
                    first_player: A,
                    config: GameConfig {
                        realistic_mulligan_guard: false,
                        ..GameConfig::default()
                    },
                },
            )
            .unwrap();
            game.state
                .objects_in(A, Zone::Hand)
                .iter()
                .any(|id| game.state.card(*id).unwrap().definition == POWDER)
                .then_some(game)
        })
        .expect("deterministic test deals contain an opening source");
    let source = stable_object(&game, POWDER);
    let old_hand = game.state.objects_in(A, Zone::Hand).to_vec();
    let members = old_hand.len();
    let pending = decision(&game, A);
    let offer = pending
        .offers
        .iter()
        .find(|offer| offer.action == Action::Choose)
        .unwrap();
    let slot = &offer.choices[0];
    assert_eq!(
        slot.options,
        vec![ChoiceValue::Target {
            target: Target::Object { object: source }
        }]
    );
    let choose = |object| Command {
        pilot: A,
        expected_revision: pending.revision,
        decision_id: pending.id,
        offer_id: offer.id,
        selection: Selection {
            choices: vec![choice(
                &slot.id,
                vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            )],
        },
    };
    let other = game
        .state
        .card(*old_hand.iter().find(|id| **id != source.id).unwrap())
        .unwrap()
        .reference();
    reject_unchanged(&mut game, &choose(other), ErrorCode::InvalidSelection);
    let command = choose(source);
    reject_unchanged(
        &mut game,
        &Command {
            pilot: B,
            ..command.clone()
        },
        ErrorCode::ForeignPilot,
    );
    let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&command).unwrap().events,
        restored.submit(&command).unwrap().events
    );
    assert_eq!(snapshot(&game), snapshot(&restored));
    for id in old_hand {
        assert_eq!(game.state.card(id).unwrap().zone, Zone::Exile);
    }
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), members);
    assert_eq!(game.state.player(A).unwrap().mulligans_taken, 0);
    assert!(
        decision(&game, A)
            .offers
            .iter()
            .any(|offer| offer.action == Action::Mulligan)
    );
    Game::restore(catalog, game.snapshot()).unwrap();
}

#[test]
fn private_top_land_play_preserves_visibility_and_does_not_authorize_top_spells() {
    let mut source = card(ELVES,"Land permission source",CardType::Creature,ManaColor::Green);
    source.abilities.push(fixture_ability(format!("{ELVES}:top"),
        AbilityKind::StaticActionPermission { permission: StaticActionPermission::LookAndPlayOwnLibraryTopLands },
        vec![], vec![]));
    let mut instant = card(BOLT, "Payable instant", CardType::Instant, ManaColor::Green);
    instant.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let definitions = vec![source, card(FOREST, "Forest", CardType::Land, ManaColor::Green), instant];
    let mut game = v6_game(definitions.clone(),vec![
        fixture_card(ELVES,A,Zone::Battlefield), fixture_card(FOREST,A,Zone::Library),
    ]);
    let top = stable_object(&game,FOREST);
    assert!(game.observe(Viewer::Seat(A)).unwrap().visible_card(top).is_some());
    assert!(game.observe(Viewer::Seat(B)).unwrap().visible_card(top).is_none());
    assert!(game.observe(Viewer::Spectator).unwrap().visible_card(top).is_none());

    let mut replay = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    let play = |action:&Action| matches!(action, Action::PlayLand { source } if *source == top);
    let chosen = command(&game,A,play,vec![]);
    game.submit(&chosen).unwrap();
    replay.submit(&chosen).unwrap();
    assert_eq!(snapshot(&game),snapshot(&replay));
    assert_eq!(game.state.card(top.id).unwrap().zone,Zone::Battlefield);

    let spell_top = v6_game(definitions,vec![
        fixture_card(ELVES,A,Zone::Battlefield), fixture_card(FOREST,A,Zone::Battlefield),
        fixture_card(BOLT,A,Zone::Library),
    ]);
    let top = stable_object(&spell_top,BOLT);
    assert!(spell_top.observe(Viewer::Seat(A)).unwrap().visible_card(top).is_some());
    assert!(decision(&spell_top,A).offers.iter().all(|offer|
        !matches!(offer.action, Action::Cast { source,.. } if source == top)));
}

#[test]
fn mayhem_land_requires_a_current_discard_and_uses_an_ordinary_land_play() {
    const MAYHEM: &str = "b2fc1d7b-924a-4833-8361-30952a8f6c97";
    let mut land = card(MAYHEM,"Mayhem land",CardType::Land,ManaColor::Green);
    land.abilities.push(fixture_ability(format!("{MAYHEM}:permission"),
        AbilityKind::StaticActionPermission { permission: StaticActionPermission::MayhemOwnLand },
        vec![], vec![]));
    let mut spell = card(BOLT,"Discard spell",CardType::Instant,ManaColor::Green);
    spell.abilities[0].instructions = vec![Operation::DiscardHands {
        players: crate::game::artifacts::RecipientRef::AllPlayers, random_count: None,
    }];
    let definitions = vec![land,spell,card(FOREST,"Forest",CardType::Land,ManaColor::Green)];
    let unrelated = v6_game(definitions.clone(),vec![fixture_card(MAYHEM,A,Zone::Graveyard)]);
    let absent = stable_object(&unrelated,MAYHEM);
    assert!(decision(&unrelated,A).offers.iter().all(|offer|
        !matches!(offer.action, Action::PlayLand { source } if source == absent)));
    let mut game = v6_game(definitions,vec![
        fixture_card(MAYHEM,A,Zone::Hand),fixture_card(BOLT,A,Zone::Hand),
        fixture_card(FOREST,A,Zone::Battlefield),
    ]);
    let cast = command(&game,A,|a|matches!(a, Action::Cast { .. }),vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let discarded = stable_object(&game,MAYHEM);
    assert_eq!(game.state.object(discarded).unwrap().zone,Zone::Graveyard);

    let mut replay = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    let order = command(&game,A,|a|matches!(a,Action::PlayLand { source } if *source==discarded),vec![]);
    game.submit(&order).unwrap();
    replay.submit(&order).unwrap();
    assert_eq!(snapshot(&game),snapshot(&replay));
    assert_eq!(game.state.card(discarded.id).unwrap().zone,Zone::Battlefield);
    assert_eq!(game.state.player(A).unwrap().land_plays_remaining,0);
}

#[test]
fn library_top_life_uses_an_active_provider_pays_exact_value_and_restores() {
    let mut citadel = card(
        CITADEL,
        "Bolas's Citadel",
        CardType::Artifact,
        ManaColor::Black,
    );
    citadel.legendary = true;
    citadel.mana_cost = Some(ManaCost {
        generic: 3,
        colored: [0, 0, 3, 0, 0, 0],
    });
    permission(&mut citadel, ActionPermissionRule::LibraryTopLife);
    citadel.abilities.push(fixture_ability(
        format!("{CITADEL}:visibility"),
        AbilityKind::StaticActionPermission {
            permission: StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::Controller,
                visibility: LibraryTopVisibility::Controller,
            },
        },
        vec![],
        vec![],
    ));
    let definitions = vec![
        citadel,
        card(
            ELVES,
            "Library creature",
            CardType::Creature,
            ManaColor::Green,
        ),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ];
    let mut game = v6_game(
        definitions.clone(),
        vec![
            fixture_card(CITADEL, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Library),
            fixture_card(ELVES, A, Zone::Library),
        ],
    );
    let is_life =
        |offer: &Offer| offered_cast_route(offer) == Some(OfferedCastRoute::LibraryTopLife);
    let missing = v6_game(
        definitions,
        vec![
            fixture_card(CITADEL, B, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Library),
            fixture_card(ELVES, A, Zone::Library),
        ],
    );
    assert!(!decision(&missing, A).offers.iter().any(is_life));
    let top = stable_object(&game, ELVES);
    assert!(
        game.observe(Viewer::Seat(A))
            .unwrap()
            .visible_card(top)
            .is_some()
    );
    assert!(
        game.observe(Viewer::Seat(B))
            .unwrap()
            .visible_card(top)
            .is_none()
    );
    let pending = decision(&game, A);
    let offer = pending.offers.iter().find(|offer| is_life(offer)).unwrap();
    let order = Command {
        pilot: A,
        expected_revision: pending.revision,
        decision_id: pending.id,
        offer_id: offer.id,
        selection: Selection::default(),
    };
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&order).unwrap().events,
        replay.submit(&order).unwrap().events
    );
    assert_eq!(game.state.player(A).unwrap().life, 39);
    assert_eq!(game.state.card(top.id).unwrap().zone, Zone::Stack);
    assert_eq!(snapshot(&game), snapshot(&replay));
    let mut forged = serde_json::to_value(game.snapshot()).unwrap();
    let events = forged["state"]["events"]["journal"].as_array_mut().unwrap();
    let authority = events
        .iter_mut()
        .find(|event| {
            event["kind"]["kind"] == "scheduler"
                && event["kind"]["data"]["kind"] == "library_top_life_authorized"
        })
        .unwrap();
    authority["kind"]["data"]["amount"] = serde_json::json!(0);
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(forged).unwrap()
        )
        .is_err()
    );
    let mut saved = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut saved, A);
    pass(&mut saved, B);
    assert!(
        decision(&saved, A)
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::PlayLand { .. }))
    );
}

#[test]
fn own_graveyard_permanent_exile_grants_only_the_committed_card_normal_play() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability, fixture_catalog_v6};

    const SOURCE: &str = "639e029c-1dc1-41cc-91ce-f22459f4c4a1";
    let mut source = card(SOURCE, "Graveyard permission source", CardType::Creature, ManaColor::Green);
    source.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    let target = |types_any| TargetRequirement::OwnGraveyard {
        predicate: ObjectPredicate { zones: vec![Zone::Graveyard], types_any, ..Default::default() },
        maximum_mana_value: None,
    };
    source.abilities.push(fixture_ability(format!("{SOURCE}:trigger:enter"), AbilityKind::Triggered {
        event: TriggerEvent::SelfEnteredBattlefield,
    }, vec![target(vec![CardType::Artifact, CardType::Battle, CardType::Creature, CardType::Enchantment,
        CardType::Land, CardType::Planeswalker])], vec![Operation::ExileOwnGraveyardPermanentForPlay]));
    let mut wrong = source.clone();
    wrong.abilities[1].targets = vec![target(vec![CardType::Land, CardType::Instant])];
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    let mut second = card(BOLT, "Wrong graveyard instant", CardType::Instant, ManaColor::Red);
    second.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut game = v6_game(vec![source, second, card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], vec![
        fixture_card(SOURCE, A, Zone::Hand), fixture_card(PLAINS, A, Zone::Graveyard),
        fixture_card(BOLT, A, Zone::Graveyard), fixture_card(MOUNTAIN, B, Zone::Graveyard),
    ]);
    let graveyard_land = stable_object(&game, PLAINS);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let offer = decision(&game, A).offers.into_iter().find(|offer|
        matches!(offer.action, Action::ChooseTriggerTargets { .. })).unwrap();
    assert_eq!(offer.choices[0].options, vec![ChoiceValue::Target { target: Target::Object { object: graveyard_land } }]);
    let select = command(&game, A, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        vec![choice(&offer.choices[0].id, offer.choices[0].options.clone())]);
    game.submit(&select).unwrap();
    pass(&mut game, A);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(pass(&mut game, B).events, pass(&mut replay, B).events);
    let exiled = stable_object(&game, PLAINS);
    assert_ne!(exiled, graveyard_land);
    assert!(game.state.play_permission(B, exiled).is_none());
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let play = command(&restored, A, |action| matches!(action, Action::PlayLand { .. }), vec![]);
    restored.submit(&play).unwrap();
    let permanent = stable_object(&restored, PLAINS);
    assert_eq!(restored.state.object(permanent).unwrap().zone, Zone::Battlefield);
    assert!(restored.state.play_permission(A, exiled).is_none());
}
