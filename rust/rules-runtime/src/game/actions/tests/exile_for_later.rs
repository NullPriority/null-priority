#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::{Keyword, fixture_ability};
use crate::game::events::event_at;
use crate::game::scheduler::Step;
use crate::game::wire::ExileForLaterKind;

const PLOT_PRICE: ManaCost = ManaCost {
    generic: 3,
    colored: [0, 0, 0, 0, 1, 0],
};

fn advance_to(game: &mut Game, turn_number: u64, step: Step, actor: SeatId) {
    for _ in 0..64 {
        let turn = game.observe(Viewer::Seat(actor)).unwrap().turn;
        if turn.number == turn_number && turn.step == step && turn.priority == Some(actor) {
            return;
        }
        let owner = game.decision_owner().unwrap();
        pass(game, owner);
    }
    panic!("did not reach turn {turn_number} {step:?} for {actor:?}");
}

fn exercise(id: &str, name: &str, kind: CardType, flash: bool, permission: CastPermission) {
    let (designation, hand_spend, cast_spend) = match permission {
        CastPermission::Foretell { mana } => (
            ExileForLaterKind::Foretell,
            2,
            u32::from(mana.generic) + mana.colored.into_iter().map(u32::from).sum::<u32>(),
        ),
        CastPermission::Plot { .. } => (ExileForLaterKind::Plot, 4, 0),
        _ => unreachable!(),
    };
    let printed_color = match &permission {
        CastPermission::Foretell { mana } => ManaColor::ALL
            .into_iter()
            .find(|color| mana.colored[color.index()] > 0)
            .unwrap(),
        _ => ManaColor::Green,
    };
    let mut spell = card(id, name, kind, printed_color);
    if kind == CardType::Instant {
        spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    }
    if flash {
        spell.keywords.push(Keyword::Flash);
        spell.abilities.push(fixture_ability(
            format!("{id}:flash"),
            AbilityKind::CastPermission {
                permission: CastPermission::PrintedFlash,
            },
            vec![],
            vec![],
        ));
    }
    spell.abilities.push(fixture_ability(
        format!("{id}:static"),
        AbilityKind::CastPermission { permission },
        vec![],
        vec![],
    ));
    let mut cards = vec![
        fixture_card(id, A, Zone::Hand),
        fixture_card(id, A, Zone::Hand),
        fixture_card(id, B, Zone::Exile),
    ];
    let lands = [
        (FOREST, "Forest", ManaColor::Green),
        (PLAINS, "Plains", ManaColor::White),
        (MOUNTAIN, "Mountain", ManaColor::Red),
        (
            "46000000-0000-0000-0000-000000000090",
            "Swamp",
            ManaColor::Black,
        ),
        (
            "46000000-0000-0000-0000-000000000091",
            "Island",
            ManaColor::Blue,
        ),
    ];
    let mut definitions = vec![spell];
    for (land, land_name, color) in lands {
        definitions.push(card(land, land_name, CardType::Land, color));
        cards.extend((0..3).map(|_| fixture_card(land, A, Zone::Battlefield)));
    }
    for seat in [A, B] {
        cards.extend((0..4).map(|_| fixture_card(FOREST, seat, Zone::Library)));
    }
    let mut game = v6_game(definitions, cards);
    let source = game
        .state
        .card(game.state.objects_in(A, Zone::Hand)[0])
        .unwrap()
        .reference();
    let picks = |action: &Action| {
        *action
            == (Action::ExileForLater {
                source,
                designation,
            })
    };
    let offer = decision(&game, A)
        .offers
        .into_iter()
        .find(|offer| picks(&offer.action))
        .unwrap();
    assert!(current_quote(&game, A, &offer, vec![]).unwrap().can_finish);
    let hand_action = command(&game, A, picks, vec![]);
    let mut foreign = hand_action.clone();
    foreign.pilot = B;
    reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
    let mut invalid = hand_action.clone();
    invalid
        .selection
        .choices
        .push(target(Target::Player { seat: B }));
    reject_unchanged(&mut game, &invalid, ErrorCode::InvalidSelection);

    let transition = game.submit(&hand_action).unwrap();
    let exile = game.state.card(source.id).unwrap().reference();
    assert_eq!(exile.incarnation, source.incarnation + 1);
    assert!(game.observe(Viewer::Seat(A)).unwrap().stack.is_empty());
    assert!(game.state.object(source).is_err());
    assert!(decision(&game, A).offers.iter().all(
        |offer| !matches!(offer.action, Action::Cast { source, .. } if source == exile)
            && !picks(&offer.action)
    ));
    let mark = game.state.exile_designation(exile).unwrap();
    let logged = event_at(&game.state, mark.action_event.unwrap()).unwrap();
    assert!(
        matches!(logged.kind, EventKind::HandExileSpecialAction { seat: A, action, spent, .. }
        if action == designation && spent.into_iter().sum::<u32>() == hand_spend)
    );
    assert!(
        transition
            .events
            .iter()
            .all(|row| !matches!(row.kind, EventKind::SpellCast { .. }))
    );
    let movement = event_at(&game.state, logged.cause.unwrap()).unwrap();
    let opponent = game.observe(Viewer::Seat(B)).unwrap();
    let our_view = game.observe(Viewer::Seat(A)).unwrap();
    assert_eq!(
        our_view.visible_card(exile).unwrap().definition.as_deref(),
        Some(id)
    );
    if designation == ExileForLaterKind::Foretell {
        assert!(
            current_characteristics(&game.state, &game.catalog, exile)
                .unwrap()
                .is_none()
        );
        let mut orphaned = game.state.clone();
        orphaned.clear_exile_designation(exile).unwrap();
        assert!(current_characteristics(&orphaned, &game.catalog, exile).is_err());
        assert!(
            opponent
                .visible_card(exile)
                .and_then(|card| card.definition.as_ref())
                .is_none()
        );
        assert!(
            !serde_json::to_string(&transition.events)
                .unwrap()
                .contains(id)
        );
        assert!(matches!(
            movement.kind,
            EventKind::ZoneChanged {
                from: None,
                to: None,
                ..
            }
        ));
    } else {
        assert_eq!(
            opponent.visible_card(exile).unwrap().definition.as_deref(),
            Some(id)
        );
        assert!(
            matches!(movement.kind, EventKind::ZoneChanged { from: None, to: Some(object), .. }
            if object == exile)
        );
    }

    let before = game.snapshot();
    let mut invalid_state = serde_json::to_value(&before).unwrap();
    let row = invalid_state["state"]["play_permissions"]["exile_designations"]
        .as_object_mut()
        .unwrap()
        .values_mut()
        .next()
        .unwrap();
    row.as_object_mut().unwrap().remove("action_event").unwrap();
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(invalid_state).unwrap(),
        )
        .is_err()
    );
    if designation == ExileForLaterKind::Foretell {
        let mut public_foretell = serde_json::to_value(&before).unwrap();
        let objects = public_foretell["state"]["cards"].as_object_mut().unwrap();
        let public_face = objects
            .values_mut()
            .find(|card| card["zone"] == "exile" && card["face_down"] == true)
            .unwrap();
        public_face["known_to"] = serde_json::json!([0, 1]);
        assert!(
            Game::restore(
                Arc::clone(&game.catalog),
                serde_json::from_value(public_foretell).unwrap()
            )
            .is_err()
        );
    }
    let mut restored = Game::restore(Arc::clone(&game.catalog), before).unwrap();
    assert_eq!(snapshot(&game), snapshot(&restored));

    let other_hand = restored.state.objects_in(A, Zone::Hand)[0];
    advance_to(&mut restored, 2, Step::PrecombatMain, B);
    let unused_exile = restored
        .state
        .card(restored.state.objects_in(B, Zone::Exile)[0])
        .unwrap()
        .reference();
    assert!(decision(&restored, B).offers.iter().all(|offer|
        !matches!(offer.action, Action::Cast { source, .. } if source == unused_exile || source == exile)));
    if designation == ExileForLaterKind::Foretell {
        let mut terminal =
            Game::restore(Arc::clone(&restored.catalog), restored.snapshot()).unwrap();
        let concede = command(
            &terminal,
            B,
            |action| *action == Action::Concede,
            vec![ChoiceInput {
                slot: "concede".into(),
                values: vec![ChoiceValue::Option {
                    id: "confirm".into(),
                }],
            }],
        );
        let ended = terminal.submit(&concede).unwrap();
        assert!(ended.events.iter().any(|row| matches!(&row.kind,
            EventKind::ForetoldCardsRevealed { owner: A, contents }
                if contents.iter().any(|face| face.object == exile && face.definition == id))));
    }

    advance_to(&mut restored, 2, Step::PrecombatMain, A);
    assert!(decision(&restored, A).offers.iter().all(|offer|
        !matches!(offer.action, Action::ExileForLater { source, .. } if source.id == other_hand)));
    let casts = |action: &Action| matches!(action, Action::Cast { source, .. } if *source == exile);
    if designation == ExileForLaterKind::Plot || kind == CardType::Creature && !flash {
        assert!(
            !decision(&restored, A)
                .offers
                .iter()
                .any(|offer| casts(&offer.action))
        );
        advance_to(&mut restored, 3, Step::PrecombatMain, A);
    } else {
        assert!(
            decision(&restored, A)
                .offers
                .iter()
                .any(|offer| casts(&offer.action))
        );
        // Refresh the resources spent on turn one before making the cast.
        advance_to(&mut restored, 3, Step::PrecombatMain, A);
    }
    let order = command(&restored, A, casts, vec![]);
    let outcome = restored.submit(&order).unwrap();
    assert!(outcome.events.iter().any(|row| matches!(row.kind,
        EventKind::SpellCast { seat: A, source, origin: Zone::Exile, spent, .. }
            if source.id == exile.id && spent.into_iter().sum::<u32>() == cast_spend)));
    assert!(restored.state.exile_designation(exile).is_none());
    Game::restore(Arc::clone(&restored.catalog), restored.snapshot()).unwrap();
}

#[test]
fn hand_special_actions_charge_the_printed_route_and_survive_restore() {
    for (id, name, card_type, flash, generic, color) in [
        (
            "0998768a-1632-4da1-8310-352582501c4b",
            "Rise of the Dread Marn",
            CardType::Instant,
            false,
            0,
            ManaColor::Black,
        ),
        (
            "0ec5a688-a884-410c-adee-ab784789d6e8",
            "Green Slime",
            CardType::Creature,
            true,
            0,
            ManaColor::Green,
        ),
        (
            "42820e09-f817-4485-a96a-ac2b0b798269",
            "Stoic Farmer",
            CardType::Creature,
            false,
            1,
            ManaColor::White,
        ),
        (
            "fc74f6a6-9064-4e1b-8dc1-446192bbc448",
            "Sage of the Beyond",
            CardType::Creature,
            false,
            4,
            ManaColor::Blue,
        ),
    ] {
        let mut colored = [0; 6];
        colored[color.index()] = 1;
        exercise(
            id,
            name,
            card_type,
            flash,
            CastPermission::Foretell {
                mana: ManaCost { generic, colored },
            },
        );
    }
    for (id, name) in [
        (
            "09117016-5fd1-4590-9867-aad65d3097e3",
            "Freestrider Commando",
        ),
        ("b653db44-ddae-44e8-8fa6-6af3232cd586", "Railway Brawler"),
    ] {
        exercise(
            id,
            name,
            CardType::Creature,
            false,
            CastPermission::Plot { mana: PLOT_PRICE },
        );
    }
}
