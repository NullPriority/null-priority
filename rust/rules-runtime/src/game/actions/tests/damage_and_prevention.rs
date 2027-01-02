#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::artifacts::ControllerRelation;
use crate::game::artifacts::Keyword;
use crate::game::artifacts::instruction_path::EffectCondition;
use crate::game::artifacts::quantity::PublicCondition;
use crate::game::layers::Modifier;
use super::{
    A, AbilityKind, Action, Arc, B, BOLT, COUNTERSPELL, CardType, ChoiceValue, CostSpec, ELVES,
    ErrorCode, EventKind, FOREST, Game, ISAMARU, MOUNTAIN, ManaColor, ObjectCost, ObjectPredicate,
    Operation, PLAINS, SelectedCost, Target, TargetRequirement, Zone, card, choice, command,
    current_characteristics, decision, events, fixed_cost, fixture_card, pass, reject_unchanged,
    snapshot, stable_object, target, v6_game,
};
use super::activated_effects::activation_regression_fixture;

#[test]
fn boast_damage_carries_paid_artifact_value_and_offset_through_restore() {
    use crate::game::artifacts::{ActivationAccess, fixture_catalog_v6};
    use crate::game::artifacts::activation_requirements::ActivationUseLimit;
    use crate::game::artifacts::cost::CostSlotId;
    use crate::game::artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef, PaidObjectCharacteristic};
    use crate::game::artifacts::selected_cost::SourceRelation;
    use crate::game::combat::declaration_slot_id;

    const ATTACKER: &str = "726020ef-3caa-46b9-a443-84e3c8c31f9a";
    const FUEL: &str = "815dd2cc-c68f-4a77-ad5a-dc300e580c3d";
    let mut attacker = activation_regression_fixture(
        ATTACKER,CardType::Creature,ActivationAccess::BattlefieldController,false,0,
        vec![TargetRequirement::AnyTarget],Operation::DamageAmount {
            target:0, amount:AmountExpr::Adjusted {
                expr:Box::new(AmountExpr::Captured(BoundAmountRef::PaidObject {
                    slot:CostSlotId(0), characteristic:PaidObjectCharacteristic::ManaValue,
                })),
                arithmetic:AmountArithmetic {offset:2,..Default::default()},
            },
        });
    let boast = attacker.abilities.last_mut().unwrap();
    let AbilityKind::Activated { activation } = &mut boast.kind else { unreachable!() };
    activation.requirements.boast = true;
    activation.requirements.condition = Some(PublicCondition::SourceAttackedThisTurn);
    activation.requirements.limit = Some(ActivationUseLimit::OncePerTurn);
    boast.costs = Some(CostSpec {
        objects:vec![ObjectCost::Selected {
            term:SelectedCost::sacrifice(1,SourceRelation::Another,Some(ObjectPredicate {
                zones:vec![Zone::Battlefield],types_any:vec![CardType::Artifact,CardType::Creature],
                ..Default::default()
            })),
        }],
        ..Default::default()
    });
    let mut incorrect = attacker.clone();
    let AbilityKind::Activated { activation } = &mut incorrect.abilities.last_mut().unwrap().kind
        else { unreachable!() };
    activation.requirements.boast = false;
    assert!(fixture_catalog_v6(vec![incorrect]).is_err());
    let mut fuel = card(FUEL,"Fuel",CardType::Artifact,ManaColor::Colorless);
    fuel.mana_cost = Some(fixed_cost(3));
    let mut game = v6_game(vec![attacker,fuel],vec![fixture_card(ATTACKER,A,Zone::Battlefield),
        fixture_card(FUEL,A,Zone::Battlefield),fixture_card(FUEL,A,Zone::Battlefield),
        fixture_card(FUEL,B,Zone::Battlefield)]);
    let attacker = stable_object(&game,ATTACKER);
    let activate = |action:&Action| matches!(action,Action::Activate { source,.. } if *source == attacker);
    assert!(!decision(&game,A).offers.iter().any(|offer|activate(&offer.action)));
    for _ in 0..24 {
        let actor = game.decision_owner().unwrap();
        if decision(&game,actor).offers.iter().any(|offer|offer.action == Action::DeclareAttackers) { break; }
        pass(&mut game,actor);
    }
    let attack = command(&game,A,|action| *action == Action::DeclareAttackers,vec![
        choice(&declaration_slot_id(attacker),vec![ChoiceValue::Target {target:Target::Player {seat:B}}]),
    ]);
    game.submit(&attack).unwrap();
    let fuel = |game: &Game, seat| game.state.battlefield().find(|card| card.definition == FUEL && card.controller == seat)
        .unwrap().reference();
    let pay = |object|vec![target(Target::Player {seat:B}),choice("cost_0",vec![ChoiceValue::CostObject {object}])];
    let before = snapshot(&game);
    let denied = command(&game,A,activate,pay(fuel(&game, B)));
    assert!(game.submit(&denied).is_err());
    assert_eq!(snapshot(&game),before);
    let accepted = command(&game,A,activate,pay(fuel(&game, A)));
    game.submit(&accepted).unwrap();
    assert_eq!(game.state.objects_in(A,Zone::Graveyard).len(),1);
    let mut reopened = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    pass(&mut reopened,A);
    pass(&mut reopened,B);
    assert_eq!(reopened.state.player(B).unwrap().life,35);
    assert!(reopened.state.battlefield().any(|card| card.definition == FUEL && card.controller == A));
    assert!(!decision(&reopened, A).offers.iter().any(|offer| activate(&offer.action)));
}

#[test]
fn source_subtype_prevention_follows_last_known_damage_source_after_restore() {
    use crate::game::artifacts::{ActivationAccess, DamageRule};
    use crate::game::artifacts::damage_rules::DamageRecipientPredicate;
    let mut ward = card(ISAMARU, "Protected creature", CardType::Creature, ManaColor::Green);
    ward.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{ISAMARU}:prevention"),
        AbilityKind::DamageRule { rule: DamageRule::PreventAll {
            source: ObjectPredicate {
                zones: vec![Zone::Battlefield], subtypes_any: vec!["desert".into()],
                ..Default::default()
            },
            recipient: DamageRecipientPredicate::SelfSource,
            combat: None, source_controller_turn_only: false, application_group: None,
        }},
        vec![], vec![],
    ));
    let dealer = |id, subtype: &str| {
        let mut land = activation_regression_fixture(
            id, CardType::Land, ActivationAccess::BattlefieldController, false,
            0, vec![TargetRequirement::AnyTarget], Operation::Damage { amount: 1, target: 0 },
        );
        land.basic = false;
        land.subtypes = vec![subtype.into()];
        land.abilities.remove(0);
        let AbilityKind::Activated { activation } = &mut land.abilities[0].kind
            else { unreachable!() };
        activation.cost.sacrifice_source = true;
        land
    };
    let mut game = v6_game(
        vec![ward, dealer(FOREST, "Desert"), dealer(PLAINS, "Plains")],
        vec![
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Battlefield),
        ],
    );
    let ward = stable_object(&game, ISAMARU);
    for (definition, amount) in [(FOREST, 0), (PLAINS, 1)] {
        let land = stable_object(&game, definition);
        let activate = command(&game, A, |action| matches!(action,
            Action::Activate { source, .. } if *source == land),
            vec![target(Target::Object { object: ward })]);
        game.submit(&activate).unwrap();
        assert_eq!(game.state.card(land.id).unwrap().zone, Zone::Graveyard);
        game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(game.state.object(ward).unwrap().marked_damage, amount);
    }
}

#[test]
fn resolved_source_shield_spends_one_shared_point_for_its_incarnation() {
    use crate::game::artifacts::{
        ActivationAccess, DamagePreventionScope,
        instruction::{DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject},
        quantity::AmountExpr,
    };

    let shield = Operation::CreateDamagePreventionShield {
        subject: DamagePreventionSubject::Any,
        mode: DamagePreventionMode::Amount { amount: AmountExpr::Fixed(1) },
        damage_kind: DamagePreventionKind::Any,
        application_group: None,
        scope: Some(DamagePreventionScope::only_source()),
        aftermath: None,
    };
    let mut invalid = shield.clone();
    let Operation::CreateDamagePreventionShield { scope, .. } = &mut invalid else { unreachable!() };
    *scope = None;
    assert!(invalid.validate().is_err());
    let mut oversized = shield.clone();
    let Operation::CreateDamagePreventionShield { mode, .. } = &mut oversized else { unreachable!() };
    *mode = DamagePreventionMode::Amount { amount: AmountExpr::Fixed(2) };
    assert!(oversized.validate().is_err());

    let activation = |id, cost, targets, operation| activation_regression_fixture(
        id, CardType::Artifact, ActivationAccess::BattlefieldController, false,
        cost, targets, operation,
    );
    let damage = |id| activation(
        id, 0, vec![TargetRequirement::AnyTarget], Operation::Damage { amount: 1, target: 0 },
    );
    let mut source = activation(ISAMARU, 2, vec![], shield);
    let mut own_damage = damage(ISAMARU).abilities.pop().unwrap();
    own_damage.id = format!("{ISAMARU}:damage");
    source.abilities.push(own_damage);
    let mut game = v6_game(
        vec![source, damage(BOLT), card(FOREST, "Forest", CardType::Land, ManaColor::Green)],
        vec![
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(BOLT, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
        ],
    );
    let forests: Vec<_> = game.state.battlefield()
        .filter(|card| card.definition == FOREST).map(|card| card.reference()).collect();
    for forest in forests {
        let activate = command(&game, A, |action| matches!(action,
            Action::Activate { source, .. } if *source == forest), vec![]);
        game.submit(&activate).unwrap();
    }
    let source = stable_object(&game, ISAMARU);
    let outsider = stable_object(&game, BOLT);
    let shield_id = format!("{ISAMARU}:activation");
    let activate = command(&game, A, |action| matches!(action,
        Action::Activate { source: actual, ability } if *actual == source && ability == &shield_id),
        vec![]);
    game.submit(&activate).unwrap();
    assert_eq!(game.state.player(A).unwrap().mana, [0; 6]);
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();

    for (dealer, recipient, expected) in [(outsider, B, 39), (source, A, 40), (source, B, 38)] {
        let activate = command(&game, A, |action| matches!(action,
            Action::Activate { source: actual, ability }
                if *actual == dealer && ability != &shield_id),
            vec![target(Target::Player { seat: recipient })]);
        game.submit(&activate).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(game.state.player(recipient).unwrap().life, expected);
    }
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn creature_token_player_or_planeswalker_damage_rejects_nontoken_creatures_after_restore() {
    use crate::game::artifacts::ActivationAccess;
    let domain = TargetRequirement::creature_token_player_or_planeswalker();
    let mut wrong = domain.clone();
    let TargetRequirement::DamageableOrPlayer { predicate } = &mut wrong else { unreachable!() };
    predicate.any_of[0].token = None;
    assert!(wrong.validate().is_err());
    let mut source = activation_regression_fixture(ISAMARU, CardType::Creature,
        ActivationAccess::BattlefieldController, false, 2, vec![domain], Operation::Damage { target: 0, amount: 1 });
    let AbilityKind::Activated { activation } = &mut source.abilities[1].kind else { unreachable!() };
    activation.cost.mana.colored[ManaColor::Red.index()] = 1;
    let mut cards = vec![fixture_card(ISAMARU, A, Zone::Battlefield),
        fixture_card(ELVES, B, Zone::Battlefield)];
    cards.extend((0..3).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
    let mut game = v6_game(vec![source, card(ELVES, "Nontoken creature", CardType::Creature, ManaColor::Green),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], cards);
    let source = stable_object(&game, ISAMARU);
    let creature = stable_object(&game, ELVES);
    let activate = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
    let forged = command(&game, A, activate, vec![target(Target::Object { object: creature })]);
    let before = game.snapshot();
    assert!(game.submit(&forged).is_err());
    assert_eq!(game.snapshot(), before);
    let legal = command(&game, A, activate, vec![target(Target::Player { seat: B })]);
    game.submit(&legal).unwrap();
    let paid = crate::game::scheduler::stack(&game.state).last().unwrap().paid_cost.as_ref().unwrap();
    assert_eq!(paid.mana_spent[ManaColor::Red.index()], 3);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for actor in [A, B] {
        assert_eq!(pass(&mut game, actor).events, pass(&mut restored, actor).events);
    }
    assert_eq!(game.state.object(creature).unwrap().marked_damage, 0);
    assert_eq!(game.state.player(B).unwrap().life, 39);
    assert_eq!(game.snapshot(), restored.snapshot());
}

#[test]
fn live_target_damage_uses_one_branch_after_restore() {
    for (target_kind, colors, keywords, predicate, bonus, expected) in [
        (
            TargetRequirement::CreatureOrPlaneswalker,
            vec![ManaColor::Green],
            vec![],
            ObjectPredicate {
                colors_all: vec![ManaColor::Green],
                ..Default::default()
            },
            6,
            6,
        ),
        (
            TargetRequirement::CreatureOrPlaneswalker,
            vec![ManaColor::Red],
            vec![],
            ObjectPredicate {
                colors_all: vec![ManaColor::Green],
                ..Default::default()
            },
            6,
            2,
        ),
        (
            TargetRequirement::Creature,
            vec![ManaColor::Red],
            vec![Keyword::Toxic],
            ObjectPredicate {
                keywords_all: vec![Keyword::Toxic],
                ..Default::default()
            },
            4,
            4,
        ),
        (
            TargetRequirement::Creature,
            vec![ManaColor::Red],
            vec![],
            ObjectPredicate {
                keywords_all: vec![Keyword::Toxic],
                ..Default::default()
            },
            4,
            2,
        ),
    ] {
        let mut spell = card(
            BOLT,
            "Conditional damage",
            CardType::Instant,
            ManaColor::Red,
        );
        spell.abilities[0].targets = vec![target_kind];
        spell.abilities[0].instructions = vec![Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::TargetMatches {
                slot: 0,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..predicate
                },
            }),
            then_body: vec![Operation::Damage {
                amount: bonus,
                target: 0,
            }],
            else_body: vec![Operation::Damage {
                amount: 2,
                target: 0,
            }],
        }];
        let mut creature = card(
            ELVES,
            "Damage recipient",
            CardType::Creature,
            ManaColor::Green,
        );
        creature.toughness = Some(8);
        creature.color_identity = vec![ManaColor::Red, ManaColor::Green];
        creature.colors = colors;
        creature.keywords = keywords;
        let mut game = v6_game(
            vec![
                spell,
                creature,
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ],
            vec![
                fixture_card(BOLT, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(ELVES, B, Zone::Battlefield),
            ],
        );
        let cast = |object| {
            command(
                &game,
                A,
                |action| matches!(action, Action::Cast { .. }),
                vec![target(Target::Object { object })],
            )
        };
        let illegal = cast(stable_object(&game, MOUNTAIN));
        let recipient = stable_object(&game, ELVES);
        let legal = cast(recipient);
        reject_unchanged(&mut game, &illegal, ErrorCode::InvalidSelection);
        game.submit(&legal).unwrap();
        let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(
            game.state.object(recipient).unwrap().marked_damage,
            expected
        );
        assert_eq!(game.state.player(B).unwrap().life, 40);
        Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }
}

#[test]
fn destroy_target_subtype_uses_live_or_departure_toughness_after_restore() {
    use crate::game::artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
    for (human, indestructible) in [(true,false),(true,true),(false,false)] {
        let mut spell = card(BOLT,"Destruction and life",CardType::Sorcery,ManaColor::Red);
        spell.abilities[0].targets = vec![TargetRequirement::Creature];
        spell.abilities[0].instructions = vec![
            Operation::DestructionBatch { batch:DestructionBatch {
                recipients:RecipientRef::AnnouncedTarget {slot:0}, regeneration:RegenerationPolicy::Allowed,
            }},
            Operation::GainLifeFromDestroyTargetSubtype {subtype:"human".into()},
        ];
        let mut creature = card(ELVES,"Target",CardType::Creature,ManaColor::Green);
        creature.toughness = Some(4);
        if human { creature.subtypes.push("human".into()); }
        if indestructible { creature.keywords.push(Keyword::Indestructible); }
        let mut game = v6_game(vec![spell,creature,card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red)],
            vec![fixture_card(BOLT,A,Zone::Hand),fixture_card(MOUNTAIN,A,Zone::Battlefield),
                fixture_card(ELVES,B,Zone::Battlefield)]);
        let target_ref = stable_object(&game, ELVES);
        let cast = command(&game,A,|action|matches!(action,Action::Cast{..}),
            vec![target(Target::Object {object:target_ref})]);
        game.submit(&cast).unwrap();
        let mut replay = Game::restore(game.catalog.clone(),game.snapshot()).unwrap();
        for seat in [A,B] {
            assert_eq!(pass(&mut game,seat).events,pass(&mut replay,seat).events);
        }
        assert_eq!(snapshot(&game),snapshot(&replay));
        assert_eq!(game.state.player(A).unwrap().life,if human {44} else {40});
        assert_eq!(game.state.card(target_ref.id).unwrap().zone,
            if indestructible {Zone::Battlefield} else {Zone::Graveyard});
    }
}

#[test]
fn life_total_lock_persists_after_restore_without_preventing_damage() {
    let mut spell = card(BOLT,"Life lock",CardType::Instant,ManaColor::White);
    spell.abilities[0].instructions = vec![
        Operation::LockControllerLifeTotalUntilEndOfTurn,
        Operation::ModifySelection {
            predicate:ObjectPredicate {zones:vec![Zone::Battlefield],
                controller:ControllerRelation::ContextController,..Default::default()},
            modifier:Modifier {keywords:vec![Keyword::Hexproof,Keyword::Indestructible],..Default::default()},
        },
    ];
    let mut hit = card(COUNTERSPELL,"Damage",CardType::Instant,ManaColor::Red);
    hit.abilities[0].targets = vec![TargetRequirement::Player];
    hit.abilities[0].instructions = vec![Operation::Damage {target:0,amount:3}];
    let mut game = v6_game(vec![
        spell,hit,card(PLAINS,"Plains",CardType::Land,ManaColor::White),
        card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red),
    ],vec![fixture_card(BOLT,A,Zone::Hand),fixture_card(PLAINS,A,Zone::Battlefield),
        fixture_card(COUNTERSPELL,B,Zone::Hand),fixture_card(MOUNTAIN,B,Zone::Battlefield)]);
    let cast = command(&game,A,|action|matches!(action,Action::Cast{..}),vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let mut replay = Game::restore(game.catalog.clone(),game.snapshot()).unwrap();
    let land = stable_object(&replay,PLAINS);
    let facts = current_characteristics(&replay.state,&replay.catalog,land).unwrap().unwrap();
    assert!(facts.has_keyword(Keyword::Hexproof) && facts.has_keyword(Keyword::Indestructible));
    assert!(events::is_life_gain_prohibited(&replay.state,&replay.catalog,A).unwrap());
    assert!(events::is_life_total_locked(&replay.state,&replay.catalog,A).unwrap());
    assert!(!events::is_life_total_locked(&replay.state,&replay.catalog,B).unwrap());
    pass(&mut replay,A);
    let damage = command(&replay,B,|action|matches!(action,Action::Cast{..}),
        vec![target(Target::Player {seat:A})]);
    replay.submit(&damage).unwrap();
    pass(&mut replay,B);
    let result = pass(&mut replay,A);
    assert!(result.events.iter().any(|event| matches!(event.kind,
        EventKind::Damage {target:events::DamageTarget::Player(A),dealt:3,..})));
    assert_eq!(replay.state.player(A).unwrap().life,40);
}
