#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::fixture_ability;
use crate::game::scheduler::{self, Step, miracle};
use crate::game::wire::DecisionKind;

const ID: &str = "46000000-0000-0000-0000-000000000098";
const DRAW: &str = "46000000-0000-0000-0000-000000000099";

fn fixture(x: bool, effect_draw: bool) -> Game {
    fixture_with_draw(x, effect_draw, Operation::Draw { amount: 2 }, vec![])
}

fn fixture_with_draw(
    x: bool, effect_draw: bool, operation: Operation, targets: Vec<TargetRequirement>,
) -> Game {
    let mut spell = card(ID, "Miracle fixture", CardType::Sorcery, ManaColor::Red);
    spell.mana_cost.as_mut().unwrap().generic = 5;
    spell.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
    spell.abilities[0].instructions = vec![Operation::Damage {
        target: 0,
        amount: 2,
    }];
    if x {
        spell.abilities[0].costs = Some(crate::game::artifacts::cost::CostSpec {
            x_units: 1,
            ..Default::default()
        });
    }
    spell.abilities.push(fixture_ability(
        format!("{ID}:trigger:front:n2"),
        AbilityKind::CastPermission {
            permission: CastPermission::Miracle {
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 1, 0, 0],
                },
                x_units: if x { 1 } else { 0 },
            },
        },
        vec![],
        vec![],
    ));
    let mut draw = card(DRAW, "Draw twice", CardType::Instant, ManaColor::Red);
    draw.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    draw.abilities[0].targets = targets;
    draw.abilities[0].instructions = vec![operation];
    let actor = if effect_draw { A } else { B };
    let mut cards = vec![
        fixture_card(MOUNTAIN, actor, Zone::Battlefield),
        fixture_card(MOUNTAIN, actor, Zone::Battlefield),
        fixture_card(MOUNTAIN, A, Zone::Library),
        fixture_card(MOUNTAIN, B, Zone::Library),
        fixture_card(MOUNTAIN, actor, Zone::Library),
        fixture_card(ID, actor, Zone::Library),
    ];
    if effect_draw {
        cards.push(fixture_card(DRAW, A, Zone::Hand));
    }
    v6_game(
        vec![
            spell,
            draw,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        cards,
    )
}

fn option(slot: &str, value: &str) -> Vec<ChoiceInput> {
    vec![ChoiceInput {
        slot: slot.into(),
        values: vec![ChoiceValue::Option { id: value.into() }],
    }]
}

fn advance_until(game: &mut Game, ready: impl Fn(&Game) -> bool) {
    for _ in 0..64 {
        if ready(game) {
            return;
        }
        let actor = game.decision_owner().unwrap();
        pass(game, actor);
    }
    panic!("Miracle fixture did not reach the expected decision");
}

fn has_slot(game: &Game, seat: SeatId, id: &str) -> bool {
    game.decision_owner() == Some(seat)
        && decision(game, seat)
            .offers
            .iter()
            .any(|offer| offer.choices.iter().any(|slot| slot.id == id))
}

fn draw_source(game: &Game, actor: SeatId) -> ObjectRef {
    game.state
        .cards()
        .find(|card| card.zone == Zone::Hand && card.owner == actor && card.definition == ID)
        .unwrap()
        .reference()
}

fn exercise(x: bool) {
    let mut game = fixture(x, false);
    advance_until(&mut game, |game| has_slot(game, B, miracle::REVEAL));
    assert_eq!(scheduler::turn(&game.state).step, Step::Draw);
    let source = draw_source(&game, B);
    assert!(
        game.observe(Viewer::Seat(A))
            .unwrap()
            .visible_card(source)
            .is_none()
    );
    let reveal = command(
        &game,
        B,
        |action| *action == Action::Choose,
        option(miracle::REVEAL, "reveal"),
    );
    let mut foreign = reveal.clone();
    foreign.pilot = A;
    reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let a = game.submit(&reveal).unwrap();
    let b = restored.submit(&reveal).unwrap();
    assert_eq!(a.events, b.events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert!(
        game.observe(Viewer::Seat(A))
            .unwrap()
            .visible_card(source)
            .is_some()
    );
    let [trigger] = scheduler::stack(&game.state) else {
        panic!("expected the printed Miracle trigger")
    };
    assert_eq!(trigger.object.source, Some(source));
    assert_eq!(
        trigger.object.program.ability.as_deref(),
        Some(format!("{ID}:trigger:front:n2").as_str())
    );
    assert_eq!(
        decision(&game, game.decision_owner().unwrap()).kind,
        DecisionKind::Priority
    );
    advance_until(&mut game, |game| has_slot(game, B, miracle::DECLINE));
    let cast = |action: &Action| matches!(action, Action::Cast { source: offered, .. } if *offered == source);
    let wrong = command(&game, B, cast, vec![target(Target::Player { seat: B })]);
    reject_unchanged(&mut game, &wrong, ErrorCode::InvalidSelection);
    let mut selection = vec![target(Target::Player { seat: A })];
    if x {
        selection.push(ChoiceInput {
            slot: "x".into(),
            values: vec![ChoiceValue::Number { value: 1 }],
        });
    }
    let d = decision(&game, B);
    let offered = d.offers.iter().find(|offer| cast(&offer.action)).unwrap();
    assert!(
        current_quote(&game, B, offered, selection.clone())
            .unwrap()
            .can_finish
    );
    let cast = command(&game, B, cast, selection);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&cast).unwrap().events,
        restored.submit(&cast).unwrap().events
    );
    let [child] = scheduler::stack(&game.state) else {
        panic!("the Miracle trigger must retire under its child")
    };
    assert_eq!(child.object.targets, [Target::Player { seat: A }]);
    let paid = child.paid_cost.as_ref().unwrap();
    assert_eq!(paid.mana_spent.iter().sum::<u32>(), if x { 2 } else { 1 });
    assert_eq!(paid.declaration.announced_x, x.then_some(1));
    assert!(game.state.object(source).is_err());
    assert_eq!(snapshot(&game), snapshot(&restored));
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn miracle_private_reveal_and_paid_fixed_target_cast_replay() {
    exercise(false);
}

#[test]
fn miracle_x_is_announced_and_paid_through_the_terminal_child() {
    exercise(true);
}

#[test]
fn miracle_reveal_interrupts_the_first_draw_of_a_multi_draw_effect() {
    let mut game = fixture(false, true);
    let start = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&start).unwrap();
    advance_until(&mut game, |game| has_slot(game, A, miracle::REVEAL));
    let source = draw_source(&game, A);
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 1);
    assert!(
        game.observe(Viewer::Seat(B))
            .unwrap()
            .visible_card(source)
            .is_none()
    );
    let decline = command(
        &game,
        A,
        |action| *action == Action::Choose,
        option(miracle::REVEAL, "decline"),
    );
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    game.submit(&decline).unwrap();
    restored.submit(&decline).unwrap();
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 2);
    assert!(
        game.observe(Viewer::Seat(B))
            .unwrap()
            .visible_card(source)
            .is_none()
    );
    assert!(scheduler::stack(&game.state).is_empty());
}

#[test]
fn public_half_library_draw_retains_original_count_through_miracle_restore() {
    use crate::game::artifacts::instruction::PublicDrawCount;
    let mut game = fixture_with_draw(false, true,
        Operation::DrawByPublicCount { quantity: PublicDrawCount::TargetHalfLibraryThenHalfLife },
        vec![TargetRequirement::Player],
    );
    let land = stable_object(&game, MOUNTAIN);
    let invalid = command(&game, A, |action| matches!(action, Action::Cast { .. }),
        vec![choice("target_0", vec![ChoiceValue::Target { target: Target::Object { object: land } }])]);
    let before = snapshot(&game);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }),
        vec![choice("target_0", vec![ChoiceValue::Target { target: Target::Player { seat: A } }])]);
    game.submit(&cast).unwrap();
    advance_until(&mut game, |game| has_slot(game, A, miracle::REVEAL));
    let unrevealed = draw_source(&game, A);
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 1);
    assert_eq!(game.state.objects_in(A, Zone::Library).len(), 2);
    assert_eq!(game.state.player(A).unwrap().life, 40);
    assert!(game.observe(Viewer::Seat(B)).unwrap().visible_card(unrevealed).is_none());
    let decline = command(&game, A, |action| *action == Action::Choose,
        option(miracle::REVEAL, "decline"));
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(game.submit(&decline).unwrap().events, restored.submit(&decline).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(restored.state.objects_in(A, Zone::Hand).len(), 2);
    assert_eq!(restored.state.player(A).unwrap().life, 20);
    assert_eq!(restored.state.player(B).unwrap().life, 40);
    assert!(scheduler::stack(&restored.state).is_empty());
}

#[test]
fn miracle_exact_x_graveyard_target_group_and_replay() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::instruction::AnnouncedTargetMove;
    let mut spell = card(
        ID,
        "Miracle grouped fixture",
        CardType::Sorcery,
        ManaColor::Red,
    );
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..Default::default()
            },
            maximum_mana_value: None,
        },
        TargetCount::AnnouncedX {
            minimum: 0,
            coefficient: 1,
            up_to: false,
        },
    )];
    spell.abilities[0].costs = Some(crate::game::artifacts::cost::CostSpec {
        x_units: 1,
        ..Default::default()
    });
    spell.abilities[0].instructions = vec![Operation::MoveAnnouncedTargets {
        movement: AnnouncedTargetMove::OwnGraveyardToBattlefield,
    }];
    spell.abilities.push(fixture_ability(
        format!("{ID}:trigger:front:n2"),
        AbilityKind::CastPermission {
            permission: CastPermission::Miracle {
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 1, 0, 0],
                },
                x_units: 1,
            },
        },
        vec![],
        vec![],
    ));
    let mut game = v6_game(
        vec![
            spell,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(
                ISAMARU,
                "One creature",
                CardType::Creature,
                ManaColor::White,
            ),
        ],
        vec![
            fixture_card(MOUNTAIN, A, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Library),
            fixture_card(ID, B, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Battlefield),
            fixture_card(MOUNTAIN, B, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Graveyard),
        ],
    );
    advance_until(&mut game, |game| has_slot(game, B, miracle::REVEAL));
    let reveal = command(
        &game,
        B,
        |action| *action == Action::Choose,
        option(miracle::REVEAL, "reveal"),
    );
    game.submit(&reveal).unwrap();
    advance_until(&mut game, |game| has_slot(game, B, miracle::DECLINE));
    let object = game
        .state
        .cards()
        .find(|card| card.definition == ISAMARU)
        .unwrap()
        .reference();
    let wanted = Target::Object { object };
    let select_x = ChoiceInput {
        slot: "x".into(),
        values: vec![ChoiceValue::Number { value: 1 }],
    };
    let select_target = ChoiceInput {
        slot: "target_group_0".into(),
        values: vec![ChoiceValue::Target {
            target: wanted.clone(),
        }],
    };
    let picks = |action: &Action| matches!(action, Action::Cast { .. });
    let before = snapshot(&game);
    let no_target = command(&game, B, picks, vec![select_x.clone()]);
    assert!(game.submit(&no_target).is_err());
    assert_eq!(snapshot(&game), before);
    let cast = command(&game, B, picks, vec![select_x, select_target]);
    game.submit(&cast).unwrap();
    let [child] = scheduler::stack(&game.state) else {
        panic!("expected only the cast Miracle")
    };
    assert_eq!(child.object.targets, vec![wanted]);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    advance_until(&mut replay, |game| scheduler::stack(&game.state).is_empty());
    assert_eq!(
        replay.state.card(object.id).unwrap().zone,
        Zone::Battlefield
    );
}
