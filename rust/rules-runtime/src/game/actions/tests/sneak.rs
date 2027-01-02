#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::fixture_ability;
use crate::game::combat::{AttackRecipient, CombatEvent, declaration_slot_id};
use crate::game::scheduler::{Step, stack};

const MIKE: &str = "1939679b-ea2e-4a75-b3ce-d7af68437484";

fn advance_to_declaration(game: &mut Game, wanted: Action, seat: SeatId) {
    for _ in 0..35 {
        let actor = game.decision_owner().unwrap();
        if actor == seat
            && decision(game, actor)
                .offers
                .iter()
                .any(|offer| offer.action == wanted)
        {
            return;
        }
        pass(game, actor);
    }
    panic!("did not reach {wanted:?}");
}

#[test]
fn michelangelo_sneak_requires_completed_blockers_and_replaces_exact_unblocked_attacker() {
    let mut mike = card(
        MIKE,
        "Michelangelo, Improviser",
        CardType::Creature,
        ManaColor::Green,
    );
    mike.legendary = true;
    mike.power = Some(4);
    mike.toughness = Some(4);
    mike.subtypes = vec!["mutant".into(), "ninja".into(), "turtle".into()];
    mike.mana_cost = Some(ManaCost {
        generic: 3,
        colored: [0, 0, 0, 0, 1, 0],
    });
    mike.abilities.push(fixture_ability(
        format!("{MIKE}:static"),
        AbilityKind::CastPermission {
            permission: CastPermission::Sneak {
                mana: ManaCost {
                    generic: 2,
                    colored: [0, 0, 0, 0, 2, 0],
                },
            },
        },
        vec![],
        vec![],
    ));
    let mut cards = vec![
        fixture_card(MIKE, A, Zone::Hand),
        fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(BOLT, A, Zone::Battlefield),
        fixture_card(ISAMARU, B, Zone::Battlefield),
    ];
    cards.extend((0..4).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
    let definitions = vec![
        mike,
        card(
            ELVES,
            "Unblocked witness",
            CardType::Creature,
            ManaColor::Green,
        ),
        card(
            BOLT,
            "Blocked witness",
            CardType::Creature,
            ManaColor::Green,
        ),
        card(ISAMARU, "Blocker", CardType::Creature, ManaColor::White),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ];
    let mut game = v6_game(definitions, cards);
    let is_sneak = |offer: &Offer| offered_cast_route(offer) == Some(OfferedCastRoute::Sneak);
    assert!(!decision(&game, A).offers.iter().any(is_sneak));
    let a = stable_object(&game, ELVES);
    let blocked = stable_object(&game, BOLT);
    let blocker = stable_object(&game, ISAMARU);
    let spell = stable_object(&game, MIKE);
    advance_to_declaration(&mut game, Action::DeclareAttackers, A);
    let attack = command(
        &game,
        A,
        |action| *action == Action::DeclareAttackers,
        [a, blocked]
            .into_iter()
            .map(|attacker| ChoiceInput {
                slot: declaration_slot_id(attacker),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            })
            .collect(),
    );
    game.submit(&attack).unwrap();
    assert!(!decision(&game, A).offers.iter().any(is_sneak));
    advance_to_declaration(&mut game, Action::DeclareBlockers, B);
    let block = command(
        &game,
        B,
        |action| *action == Action::DeclareBlockers,
        vec![ChoiceInput {
            slot: declaration_slot_id(blocker),
            values: vec![ChoiceValue::Target {
                target: Target::Object { object: blocked },
            }],
        }],
    );
    game.submit(&block).unwrap();
    assert_eq!(
        game.observe(Viewer::Seat(A)).unwrap().turn.step,
        Step::DeclareBlockers
    );
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let pending = decision(&game, A);
    let offer = pending.offers.iter().find(|offer| is_sneak(offer)).unwrap();
    let slot = offer
        .choices
        .iter()
        .find(|slot| {
            !slot.options.is_empty()
                && slot
                    .options
                    .iter()
                    .all(|value| matches!(value, ChoiceValue::CostObject { .. }))
        })
        .unwrap();
    assert_eq!(slot.options, vec![ChoiceValue::CostObject { object: a }]);
    let order_for = |object| Command {
        pilot: A,
        expected_revision: pending.revision,
        decision_id: pending.id,
        offer_id: offer.id,
        selection: Selection {
            choices: vec![ChoiceInput {
                slot: slot.id.clone(),
                values: vec![ChoiceValue::CostObject { object }],
            }],
        },
    };
    for invalid in [blocked, blocker] {
        reject_unchanged(&mut game, &order_for(invalid), ErrorCode::InvalidSelection);
    }
    let cast = order_for(a);
    reject_unchanged(
        &mut game,
        &Command {
            pilot: B,
            ..cast.clone()
        },
        ErrorCode::ForeignPilot,
    );
    let quote = current_quote(&game, A, offer, cast.selection.choices.clone())
        .unwrap()
        .price
        .unwrap();
    assert_eq!((quote.generic, quote.colored), (2, [0, 0, 0, 0, 2, 0]));
    game.submit(&cast).unwrap();
    assert_eq!(game.state.card(a.id).unwrap().zone, Zone::Hand);
    assert!(!game.state.combat().is_attacking(a));
    let top = stack(&game.state).last().unwrap();
    let paid = top.paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.cast_method, CastMethod::Sneak);
    assert_eq!(paid.mana_spent, [0, 0, 0, 0, 4, 0]);
    let mut tampered = serde_json::to_value(game.snapshot()).unwrap();
    tampered["state"]["scheduler"]["stack"][0]["paid_cost"]["objects"][0]["object"] =
        serde_json::to_value(blocked).unwrap();
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(tampered).unwrap()
        )
        .is_err()
    );

    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        let order = command(&game, seat, |action| *action == Action::Pass, vec![]);
        assert_eq!(
            game.submit(&order).unwrap().events,
            restored.submit(&order).unwrap().events
        );
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
    let arrived = game.state.card(spell.id).unwrap();
    assert_eq!(arrived.zone, Zone::Battlefield);
    assert!(arrived.tapped);
    let assignment = game
        .state
        .combat()
        .attacks()
        .find(|assignment| assignment.attacker == arrived.reference())
        .unwrap();
    assert_eq!(assignment.recipient(), AttackRecipient::Player(B));
    assert!(
        crate::game::events::journal(&game.state)
            .iter()
            .any(|row| matches!(row.kind,
        EventKind::Combat(CombatEvent::EnteredAttacking { assignment, .. })
            if assignment.attacker == arrived.reference()))
    );
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}
