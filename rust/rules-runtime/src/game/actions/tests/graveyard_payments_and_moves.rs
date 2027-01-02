#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::{
    A, AbilityKind, Action, ActivationResult, ActivationSpec, Arc, B, BOLT, CLAW, COUNTERSPELL,
    CardType, CastPermission, ChoiceValue, Command, ELVES, FOREST, Game, ISAMARU, MOUNTAIN,
    ManaColor, ObjectPredicate, Offer, OfferedCastRoute, Operation, PLAINS, SIGNET, STONE, SeatId,
    Selection, Target, TargetRequirement, Zone, card, choice, command, decision, fixed_cost,
    fixture_card, offered_cast_route, pass, snapshot, stable_object, target, v6_card, v6_game,
};
use super::activated_effects::activation_regression_fixture;

#[test]
fn graveyard_surcharge_counts_only_other_creature_cards_in_the_payers_graveyard() {
    let mut spell = card(ISAMARU, "Graveyard surcharge witness", CardType::Creature, ManaColor::White);
    spell.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{ISAMARU}:graveyard"),
        AbilityKind::CastPermission {
            permission: CastPermission::GraveyardPaid {
                mana: None, life: 0, selected: None, creature_surcharge: true,
            },
        },
        vec![], vec![],
    ));
    let setup = |sources| {
        let mut cards = vec![
            fixture_card(ISAMARU, A, Zone::Graveyard),
            fixture_card(ELVES, A, Zone::Graveyard),
            fixture_card(ELVES, B, Zone::Graveyard),
            fixture_card(PLAINS, A, Zone::Graveyard),
        ];
        cards.extend((0..sources).map(|_| fixture_card(PLAINS, A, Zone::Battlefield)));
        v6_game(
            vec![spell.clone(), card(PLAINS, "Plains", CardType::Land, ManaColor::White),
                card(ELVES, "Creature in graveyard", CardType::Creature, ManaColor::Green)],
            cards,
        )
    };
    let is_route = |offer: &Offer| offered_cast_route(offer) == Some(OfferedCastRoute::GraveyardPaid);
    assert!(!decision(&setup(1), A).offers.iter().any(is_route));
    let mut game = setup(2);
    let pending = decision(&game, A);
    let offer = pending.offers.iter().find(|offer| is_route(offer)).unwrap();
    let command = Command {
        pilot: A, expected_revision: pending.revision, decision_id: pending.id, offer_id: offer.id,
        selection: Selection::default(),
    };
    game.submit(&command).unwrap();
    let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let entry = &crate::game::scheduler::stack(&restored.state)[0];
    assert_eq!(entry.paid_cost.as_ref().unwrap().mana_spent.iter().sum::<u32>(), 2);
}

#[test]
fn paid_graveyard_cast_excludes_the_source_and_restores_its_payment() {
    use crate::game::artifacts::selected_cost::{SelectedCost, SourceRelation};
    let mut spell = card(ISAMARU, "Graveyard exile witness", CardType::Creature, ManaColor::White);
    spell.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{ISAMARU}:graveyard"),
        AbilityKind::CastPermission {
            permission: CastPermission::GraveyardPaid {
                mana: None,
                life: 2,
                creature_surcharge: false,
                selected: Some(SelectedCost::exile_from_graveyard(
                    1, SourceRelation::Another, Some(ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        types_all: vec![CardType::Creature],
                        ..Default::default()
                    }),
                )),
            },
        },
        vec![], vec![],
    ));
    let setup = |has_own_creature| {
        let mut cards = vec![
            fixture_card(ISAMARU, A, Zone::Graveyard),
            fixture_card(PLAINS, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Graveyard),
            fixture_card(ELVES, B, Zone::Graveyard),
        ];
        if has_own_creature {
            cards.push(fixture_card(ELVES, A, Zone::Graveyard));
        }
        v6_game(
            vec![spell.clone(), card(PLAINS, "Plains", CardType::Land, ManaColor::White),
                card(ELVES, "Creature payment", CardType::Creature, ManaColor::Green)],
            cards,
        )
    };
    let is_route = |offer: &Offer| offered_cast_route(offer) == Some(OfferedCastRoute::GraveyardPaid);
    assert!(!decision(&setup(false), A).offers.iter().any(is_route));
    let mut game = setup(true);
    let pending = decision(&game, A);
    let offer = pending.offers.iter().find(|offer| is_route(offer)).unwrap();
    let slot = offer.choices.iter().find(|slot| matches!(
        slot.options.first(), Some(ChoiceValue::CostObject { .. })
    )).unwrap();
    assert_eq!((slot.min, slot.max, slot.options.len()), (1, 1, 1));
    let order = |options| Command {
        pilot: A, expected_revision: pending.revision, decision_id: pending.id, offer_id: offer.id,
        selection: Selection { choices: vec![choice(&slot.id, options)] },
    };
    let cast_source = stable_object(&game, ISAMARU);
    let foreign = game.state.objects_in(B, Zone::Graveyard)[0];
    let foreign = game.state.card(foreign).unwrap().reference();
    let before = snapshot(&game);
    for object in [cast_source, foreign] {
        assert!(game.submit(&order(vec![ChoiceValue::CostObject { object }])).is_err());
        assert_eq!(snapshot(&game), before);
    }
    let command = order(slot.options.clone());
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(game.submit(&command).unwrap().events, replay.submit(&command).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert_eq!(game.state.player(A).unwrap().life, 38);
    assert_eq!(game.state.objects_in(A, Zone::Exile).len(), 1);
    assert_eq!(game.state.objects_in(B, Zone::Graveyard).len(), 1);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.object(stable_object(&restored, ISAMARU)).unwrap().zone, Zone::Battlefield);
}

#[test]
fn selected_player_graveyards_exile_only_bound_pilots_and_draw_with_zero_after_restore() {
    use crate::game::artifacts::{ActivationAccess, fixture_catalog_v6};
    use crate::game::artifacts::action_targets::{TargetCount,TargetGroup,TargetGroupId};
    use crate::game::artifacts::instruction::PublicZoneSelection;
    const CRYSTAL: &str = "1792dd03-eb36-4673-8bd9-b6e64dfcb8c3";
    let mut crystal = activation_regression_fixture(
        CRYSTAL,CardType::Artifact,ActivationAccess::BattlefieldController,
        true,2,vec![],Operation::MovePublicZoneSet {
            selection:PublicZoneSelection::AnnouncedPlayerGraveyardsToExile,
        });
    crystal.mana_cost = Some(fixed_cost(4));
    let activation = crystal.abilities.last_mut().unwrap();
    let AbilityKind::Activated { activation: price } = &mut activation.kind else { unreachable!() };
    price.cost.sacrifice_source = true;
    activation.instructions.push(Operation::Draw {amount:1});
    activation.target_groups = vec![TargetGroup::new(TargetGroupId(0),TargetRequirement::Player,
        TargetCount::AnyNumber {minimum:0})];
    let mut wrong = crystal.clone();
    wrong.abilities.last_mut().unwrap().target_groups[0].requirement = TargetRequirement::Creature;
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    for selected in [vec![],vec![B],vec![A,B]] {
        let mut game = v6_game(vec![crystal.clone(),card(FOREST,"Forest",CardType::Land,ManaColor::Green)],vec![
            fixture_card(CRYSTAL,A,Zone::Battlefield),fixture_card(FOREST,A,Zone::Battlefield),
            fixture_card(FOREST,A,Zone::Battlefield),fixture_card(FOREST,A,Zone::Library),
            fixture_card(FOREST,A,Zone::Graveyard),fixture_card(FOREST,B,Zone::Graveyard),
        ]);
        let source = stable_object(&game,CRYSTAL);
        let activate = |action:&Action| matches!(action,Action::Activate {source:actual,..} if *actual == source);
        let targets = |seats:&[SeatId]| if seats.is_empty() { vec![] } else {
            vec![choice("target_group_0",seats.iter().map(|&seat|
                ChoiceValue::Target {target:Target::Player {seat}}).collect())]
        };
        let before = snapshot(&game);
        let repeated = command(&game,A,activate,targets(&[B,B]));
        assert!(game.submit(&repeated).is_err());
        assert_eq!(snapshot(&game),before);
        let action = command(&game,A,activate,targets(&selected));
        game.submit(&action).unwrap();
        let mut reopened = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
        for actor in [A,B] {
            assert_eq!(pass(&mut game,actor).events,pass(&mut reopened,actor).events);
        }
        assert_eq!(reopened.state.objects_in(A,Zone::Hand).len(),1);
        assert_eq!(reopened.state.objects_in(A,Zone::Exile).len(),
            if selected.contains(&A) {2} else {0});
        assert_eq!(reopened.state.objects_in(B,Zone::Exile).len(),
            usize::from(selected.contains(&B)));
    }
}

#[test]
fn graveyard_permanent_type_gate_ignores_kindred_instants_and_opposing_types() {
    use crate::game::artifacts::quantity::{
        ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, ZoneScope,
    };
    use crate::game::artifacts::{CardFaceDefinition, CardLayout, fixture_ability};

    let mut transform = v6_card(STONE, "Front // Back", CardType::Artifact, ManaColor::Colorless, Some(fixed_cost(0)));
    transform.layout = CardLayout::Transform;
    transform.secondary_face = Some(CardFaceDefinition {
        face_id: "Back".into(), name: "Back".into(), card_types: vec![CardType::Land],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
        power: None, toughness: None, loyalty: None, defense: None, keywords: vec![], colors: vec![],
        mana_cost: None, aura_enchant: None, saga_final_chapter: None,
        abilities: vec![fixture_ability(format!("{STONE}:activated:Back:n1"), AbilityKind::Activated {
            activation: ActivationSpec::from_v1(ManaColor::Colorless),
        }, vec![], vec![])],
    });
    let mut activation = ActivationSpec::from_v1(ManaColor::Colorless);
    activation.result = ActivationResult::Stack;
    activation.cost.mana = fixed_cost(4);
    activation.requirements.condition = Some(PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity: QueryQuantity {
            domain: QueryDomain::Graveyard { scope: ZoneScope::Controller },
            predicate: ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() },
            reduction: QueryReduction::DistinctPermanentTypes,
        },
        minimum: 4,
    });
    let ability_id = format!("{STONE}:transform");
    transform.abilities.push(fixture_ability(
        ability_id.clone(), AbilityKind::Activated { activation },
        vec![], vec![Operation::Transform { target: None }],
    ));
    let mut kindred = card(BOLT, "Kindred instant", CardType::Instant, ManaColor::Red);
    kindred.card_types.push(CardType::Kindred);
    kindred.subtypes.push("elf".into());
    kindred.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut artifact_creature = card(CLAW, "Artifact creature", CardType::Creature, ManaColor::Colorless);
    artifact_creature.card_types.push(CardType::Artifact);
    let mut response = v6_card(
        COUNTERSPELL, "Transform a permanent", CardType::Instant, ManaColor::Blue, Some(fixed_cost(0)),
    );
    response.abilities[0].targets = vec![TargetRequirement::Object {
        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
    }];
    response.abilities[0].instructions = vec![Operation::Transform { target: Some(0) }];
    let make = |include_enchantment| {
        let mut cards = vec![
            fixture_card(STONE, A, Zone::Battlefield), fixture_card(CLAW, A, Zone::Graveyard),
            fixture_card(BOLT, A, Zone::Graveyard), fixture_card(PLAINS, A, Zone::Graveyard),
            fixture_card(SIGNET, B, Zone::Graveyard), fixture_card(COUNTERSPELL, A, Zone::Hand),
        ];
        cards.extend((0..4).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        if include_enchantment {
            cards.push(fixture_card(SIGNET, A, Zone::Graveyard));
        }
        v6_game(vec![transform.clone(), kindred.clone(), artifact_creature.clone(), response.clone(),
            card(SIGNET, "Enchantment", CardType::Enchantment, ManaColor::Black),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(PLAINS, "Plains", CardType::Land, ManaColor::White)], cards)
    };
    let pick = |action: &Action| matches!(action, Action::Activate { ability, .. } if *ability == ability_id);
    assert!(!decision(&make(false), A).offers.iter().any(|offer| pick(&offer.action)));
    let mut game = make(true);
    let source = stable_object(&game, STONE);
    let activate = command(&game, A, pick, vec![]);
    game.submit(&activate).unwrap();
    assert!(game.state.object(source).unwrap().tapped);
    let mut answered = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let reply = command(&answered, A, |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: source })]);
    answered.submit(&reply).unwrap();
    pass(&mut answered, A);
    pass(&mut answered, B);
    assert_eq!(answered.state.object(source).unwrap().face_state(), crate::game::state::FaceState::Back);
    pass(&mut answered, A);
    pass(&mut answered, B);
    assert_eq!(answered.state.object(source).unwrap().face_state(), crate::game::state::FaceState::Back);

    pass(&mut game, A);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(pass(&mut game, B).events, pass(&mut replay, B).events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert_eq!(game.state.object(source).unwrap().face_state(), crate::game::state::FaceState::Back);
}
