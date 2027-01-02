#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric,
    ZoneScope,
};
use crate::game::artifacts::{
    CastPermission, ControllerRelation, Keyword, fixture_ability, fixture_catalog_v6,
};

const PROBE: &str = "bb99b30d-c912-484a-949b-3affb7042e3a";
const RATTLEWURM: &str = "510659d6-69b4-4b04-8836-08b76213954e";
const GRAVEYARD_SHIFT: &str = "da8a93c6-66e2-492d-8894-397ba9ec5a87";
const TAKE_FOR_A_RIDE: &str = "4f815ca4-0197-48c7-bfa2-5eb937c615e6";

fn install_flash(
    source: &mut CardDefinition,
    domain: QueryDomain,
    predicate: ObjectPredicate,
    reduction: QueryReduction,
    minimum: i32,
) {
    let condition = Box::new(PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity: QueryQuantity {
            domain,
            predicate,
            reduction,
        },
        minimum,
    });
    source.abilities.push(fixture_ability(
        format!("{}:static:front:n1", source.id),
        AbilityKind::CastPermission {
            permission: CastPermission::FlashIf {
                condition: condition.clone(),
            },
        },
        vec![],
        vec![],
    ));
    for (scope, suffix) in [
        (Zone::Battlefield, "flash-keyword"),
        (Zone::Stack, "flash-stack"),
    ] {
        source.abilities.push(fixture_ability(
            format!("{}:static:front:n1:{suffix}", source.id),
            AbilityKind::ConditionalFlashKeyword {
                scope,
                condition: condition.clone(),
            },
            vec![],
            vec![],
        ));
    }
}

fn instant(id: &str, targeted: bool) -> CardDefinition {
    let mut spell = v6_card(
        id,
        "Priority test instant",
        CardType::Instant,
        ManaColor::Red,
        Some(fixed_cost(0)),
    );
    if targeted {
        spell.abilities[0].targets = vec![TargetRequirement::AnyTarget];
        spell.abilities[0].instructions = vec![Operation::Damage {
            target: 0,
            amount: 1,
        }];
    } else {
        spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    }
    spell
}

fn is_cast(action: &Action, object: ObjectRef) -> bool {
    matches!(action, Action::Cast { source, .. } if *source == object)
}

fn has_offer(game: &Game, object: ObjectRef) -> bool {
    decision(game, A)
        .offers
        .iter()
        .any(|offer| is_cast(&offer.action, object))
}

fn has_flash(game: &Game, object: ObjectRef) -> bool {
    current_characteristics(&game.state, &game.catalog, object)
        .unwrap()
        .unwrap()
        .has_keyword(Keyword::Flash)
}

fn cast(game: &mut Game, object: ObjectRef, choices: Vec<ChoiceInput>) {
    let command = command(game, A, |action| is_cast(action, object), choices);
    game.submit(&command).unwrap();
}

#[test]
fn conditional_flash_tracks_live_control_and_preserves_layer_and_origin_rules() {
    let mut source = v6_card(
        RATTLEWURM,
        "Colossal Rattlewurm",
        CardType::Creature,
        ManaColor::Green,
        Some(fixed_cost(0)),
    );
    install_flash(
        &mut source,
        QueryDomain::Battlefield,
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Land],
            subtypes_all: vec!["desert".into()],
            ..ObjectPredicate::default()
        },
        QueryReduction::Count,
        1,
    );
    let mut malformed = source.clone();
    malformed.abilities.pop();
    assert!(fixture_catalog_v6(vec![malformed]).is_err());

    let mut desert = card(
        PLAINS,
        "Desert fixture",
        CardType::Land,
        ManaColor::Colorless,
    );
    desert.basic = false;
    desert.subtypes = vec!["desert".into()];
    let mut game = v6_game(
        vec![source, desert, instant(PROBE, false)],
        vec![
            fixture_card(RATTLEWURM, A, Zone::Hand),
            fixture_card(RATTLEWURM, A, Zone::Graveyard),
            fixture_card(PROBE, A, Zone::Hand),
            fixture_card(PLAINS, B, Zone::Battlefield),
        ],
    );
    let hand_id = game
        .state
        .objects_in(A, Zone::Hand)
        .iter()
        .copied()
        .find(|id| game.state.card(*id).unwrap().definition == RATTLEWURM)
        .unwrap();
    let source = game.state.card(hand_id).unwrap().reference();
    let graveyard = game
        .state
        .card(game.state.objects_in(A, Zone::Graveyard)[0])
        .unwrap()
        .reference();
    let desert = stable_object(&game, PLAINS);
    let probe = stable_object(&game, PROBE);
    cast(&mut game, probe, vec![]);
    assert!(!has_offer(&game, source));
    game.state.change_control(desert, A).unwrap();
    assert!(has_offer(&game, source));
    assert!(!has_offer(&game, graveyard));
    assert!(
        crate::game::layers::casting_characteristics(
            &game.state,
            &game.catalog,
            crate::game::layers::CastingSubject {
                source,
                actor: A,
                origin: Zone::Hand
            },
        )
        .unwrap()
        .has_keyword(Keyword::Flash)
    );

    cast(&mut game, source, vec![]);
    let spell = game.state.card(source.id).unwrap().reference();
    assert_eq!(game.state.object(spell).unwrap().zone, Zone::Stack);
    assert!(has_flash(&game, spell));
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert!(has_flash(&restored, spell));
    pass(&mut restored, A);
    pass(&mut restored, B);
    let permanent = restored.state.card(source.id).unwrap().reference();
    assert_eq!(
        restored.state.object(permanent).unwrap().zone,
        Zone::Battlefield
    );
    assert!(has_flash(&restored, permanent));
    restored.state.change_control(desert, B).unwrap();
    assert!(!has_flash(&restored, permanent));
}

#[test]
fn conditional_flash_counts_distinct_owned_graveyard_values() {
    let mut source = v6_card(
        GRAVEYARD_SHIFT,
        "Graveyard Shift",
        CardType::Sorcery,
        ManaColor::Black,
        Some(fixed_cost(0)),
    );
    source.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    install_flash(
        &mut source,
        QueryDomain::Graveyard {
            scope: ZoneScope::Controller,
        },
        ObjectPredicate {
            zones: vec![Zone::Graveyard],
            token: Some(false),
            ..ObjectPredicate::default()
        },
        QueryReduction::DistinctManaValues,
        5,
    );
    let mut cards = vec![
        fixture_card(GRAVEYARD_SHIFT, A, Zone::Hand),
        fixture_card(PROBE, A, Zone::Hand),
    ];
    let mut definitions = vec![source, instant(PROBE, false)];
    let mut extra = String::new();
    for value in 1..=5 {
        let id = format!("b7b8779c-4082-4b13-a896-94611b5230{value:02}");
        definitions.push(v6_card(
            &id,
            "Mana value fixture",
            CardType::Creature,
            ManaColor::Black,
            Some(fixed_cost(value)),
        ));
        if value < 5 {
            cards.push(fixture_card(&id, A, Zone::Graveyard));
            cards.push(fixture_card(&id, A, Zone::Graveyard));
        } else {
            cards.push(fixture_card(&id, B, Zone::Graveyard));
            cards.push(fixture_card(&id, A, Zone::Exile));
            extra = id;
        }
    }
    let mut game = v6_game(definitions, cards);
    let source = stable_object(&game, GRAVEYARD_SHIFT);
    let probe = stable_object(&game, PROBE);
    cast(&mut game, probe, vec![]);
    assert!(!has_offer(&game, source));
    let own_exiled = game
        .state
        .card(game.state.objects_in(A, Zone::Exile)[0])
        .unwrap()
        .reference();
    assert_eq!(game.state.object(own_exiled).unwrap().definition, extra);
    game.state
        .move_object(own_exiled, Zone::Graveyard, None)
        .unwrap();
    cast(&mut game, source, vec![]);
    assert!(has_flash(
        &game,
        game.state.card(source.id).unwrap().reference()
    ));
}

#[test]
fn conditional_flash_reads_its_casting_seats_committed_crime() {
    let mut source = v6_card(
        TAKE_FOR_A_RIDE,
        "Take for a Ride",
        CardType::Sorcery,
        ManaColor::Red,
        Some(fixed_cost(0)),
    );
    source.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    install_flash(
        &mut source,
        QueryDomain::TurnHistory(TurnMetric::CommittedCrime {
            scope: ZoneScope::Controller,
        }),
        ObjectPredicate::default(),
        QueryReduction::Count,
        1,
    );
    let mut game = v6_game(
        vec![source, instant(PROBE, false), instant(BOLT, true)],
        vec![
            fixture_card(TAKE_FOR_A_RIDE, A, Zone::Hand),
            fixture_card(PROBE, A, Zone::Hand),
            fixture_card(BOLT, A, Zone::Hand),
        ],
    );
    let source = stable_object(&game, TAKE_FOR_A_RIDE);
    let probe = stable_object(&game, PROBE);
    let crime = stable_object(&game, BOLT);
    cast(&mut game, probe, vec![]);
    assert!(!has_offer(&game, source));
    cast(&mut game, crime, vec![target(Target::Player { seat: B })]);
    assert!(events::has_committed_crime_in_turn(
        &game.state,
        game.state.turn_sequence(),
        A
    ));
    assert!(!events::has_committed_crime_in_turn(
        &game.state,
        game.state.turn_sequence(),
        B
    ));
    cast(&mut game, source, vec![]);
    assert!(has_flash(
        &game,
        game.state.card(source.id).unwrap().reference()
    ));
}
