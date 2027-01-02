#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::{
    ControllerRelation, Keyword, TokenDefinition, TriggerEvent, fixture_ability, fixture_catalog_v6_with_tokens,
    instruction::CreatureTypeChoiceEffect,
};
use crate::game::combat::declaration_slot_id;
use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};

#[test]
fn equipped_combat_connive_uses_committed_damage_and_authenticates_private_restore() {
    use crate::game::artifacts::{ConniveCardRef, ConnivePlayerRef, CounterKind};
    use crate::game::artifacts::trigger::PlayerRelation;
    const EQUIPMENT: &str = "a912707a-c149-4920-a19f-f2eb8628dc80";
    const OBSERVER: &str = "a912707a-c149-4920-a19f-f2eb8628dc81";
    let mut equipment = card(EQUIPMENT, "Connive equipment", CardType::Artifact, ManaColor::Colorless);
    equipment.subtypes = vec!["equipment".into()];
    let mut equip = ActivationSpec::from_v1(ManaColor::White);
    equip.cost.mana = fixed_cost(0);
    equip.cost.tap_source = false;
    equip.result = ActivationResult::Stack;
    equip.timing = ActivationTiming::Sorcery;
    equipment.abilities.push(fixture_ability(format!("{EQUIPMENT}:equip"), AbilityKind::Activated { activation:equip },
        vec![TargetRequirement::Object { predicate:ObjectPredicate {
            zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],
            controller:ControllerRelation::ContextController,..Default::default()
        }}],vec![Operation::AttachSource { target:0 }]));
    let timing = |timing| TriggerEvent::Subscription(Subscription {
        source:SourceRoster::Battlefield,timing,cardinality:Cardinality::EachMember,limit:None,intervening:None,
    });
    equipment.abilities.push(fixture_ability(format!("{EQUIPMENT}:connive"),AbilityKind::Triggered {
        event:timing(Timing::EquippedCombatDamageToPlayer),
    },vec![],vec![Operation::Connive {
        card: ConniveCardRef::EquippedCombatDealer, player: ConnivePlayerRef::SourceConniveController, count:1,
    }]));
    let mut attacker = card(ELVES,"Wearer",CardType::Creature,ManaColor::Green);
    attacker.keywords = vec![Keyword::Haste];
    let mut observer = card(OBSERVER,"Connive observer",CardType::Creature,ManaColor::Black);
    observer.subtypes = vec!["villain".into()];
    observer.abilities.push(fixture_ability(format!("{OBSERVER}:counters"), AbilityKind::Triggered {
        event:timing(Timing::Library { action:events::LibraryTiming::ConnivingCreatureController,
            player:PlayerRelation::Controller }),
    },vec![],vec![Operation::PlaceCountersOnSet {
        predicate:ObjectPredicate {
            zones:vec![Zone::Battlefield],controller:ControllerRelation::ContextController,
            subtypes_all:vec!["villain".into()], ..Default::default()
        },kind:CounterKind::PlusOnePlusOne,count:1,
    }]));
    let mut nonland = card(BOLT, "Nonland to discard", CardType::Instant, ManaColor::Red);
    nonland.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    nonland.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 3 }];
    let mut game = v6_game(vec![
        equipment,attacker,observer,card(ISAMARU,"Blocker",CardType::Creature,ManaColor::White),
        card(PLAINS,"Land to discard",CardType::Land,ManaColor::White),
        nonland,
    ],vec![
        fixture_card(EQUIPMENT,A,Zone::Battlefield),fixture_card(ELVES,A,Zone::Battlefield),
        fixture_card(OBSERVER,A,Zone::Battlefield),fixture_card(OBSERVER,B,Zone::Battlefield),
        fixture_card(ISAMARU,B,Zone::Battlefield),fixture_card(PLAINS,A,Zone::Library),
        fixture_card(BOLT,A,Zone::Library),
    ]);
    let wearer = stable_object(&game, ELVES);
    let land = stable_object(&game, PLAINS);
    let nonland = stable_object(&game, BOLT);
    let blocker = stable_object(&game, ISAMARU);
    let attach = command(&game, A, |action| matches!(action, Action::Activate { ability, .. } if ability.ends_with(":equip")),
        vec![target(Target::Object { object: wearer })]);
    game.submit(&attach).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    for _ in 0..32 {
        if decision(&game,game.decision_owner().unwrap()).offers.iter().any(|offer| offer.action==Action::DeclareAttackers) {break;}
        let seat=game.decision_owner().unwrap();
        pass(&mut game,seat);
    }
    let attack = command(&game,A,|action|*action==Action::DeclareAttackers,
        vec![choice(&declaration_slot_id(wearer),vec![ChoiceValue::Target { target:Target::Player { seat:B } }])]);
    game.submit(&attack).unwrap();
    for _ in 0..32 {
        let seat=game.decision_owner().unwrap();
        let next=decision(&game,seat);
        if next.offers.iter().any(|offer|offer.action==Action::Choose) {break;}
        if next.offers.iter().any(|offer|offer.action==Action::DeclareBlockers) {
            let no_blocks=command(&game,seat,|action|*action==Action::DeclareBlockers,vec![]);
            game.submit(&no_blocks).unwrap();
        } else {pass(&mut game,seat);}
    }
    let pick = decision(&game,A);
    let [slot] = pick.offers[0].choices.as_slice() else { panic!("expected only connive discard selection"); };
    assert_eq!((slot.min,slot.max),(2,2));
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let land=game.state.card(land.id).unwrap().reference();
    let nonland=game.state.card(nonland.id).unwrap().reference();
    let reply = |cards: [ObjectRef;2]| command(&game,A,|action|*action==Action::Choose,
        vec![choice(&slot.id,cards.into_iter().map(|object|ChoiceValue::Target {
            target:Target::Object { object }
        }).collect())]);
    let invalid = reply([land,blocker]);
    let valid = reply([land,nonland]);
    reject_unchanged(&mut game,&invalid,ErrorCode::InvalidSelection);
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    assert_eq!(game.submit(&valid).unwrap().events,restored.submit(&valid).unwrap().events);
    assert_eq!(snapshot(&game),snapshot(&restored));
    assert_eq!(game.state.counter_kind_count(wearer,CounterKind::PlusOnePlusOne).unwrap(),1);
    pass(&mut game,A);
    pass(&mut game,B);
    for card in game.state.battlefield().filter(|card|card.definition==OBSERVER) {
        assert_eq!(game.state.counter_kind_count(card.reference(),CounterKind::PlusOnePlusOne).unwrap(),
            u32::from(card.controller==A));
    }
}

#[test]
fn equipped_combat_hit_public_type_choice_makes_only_controlled_creature_treasures() {
    const EQUIPMENT: &str = "a912707a-c149-4920-a19f-f2eb8628db26";
    const OTHER: &str = "a912707a-c149-4920-a19f-f2eb8628db27";
    let ability = format!("{EQUIPMENT}:combat");
    let token_id = format!("token:{ability}:0");
    let mut mana = ActivationSpec::from_v1(ManaColor::White);
    mana.cost.sacrifice_source = true;
    mana.result = ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
        vec![ManaColor::White,ManaColor::Blue,ManaColor::Black,ManaColor::Red,ManaColor::Green]
    )));
    let token = TokenDefinition {
        id:token_id.clone(),parent_card:EQUIPMENT.into(),parent_ability:ability.clone(),
        instruction_path:None,definition_sha256:String::new(),name:"Treasure Token".into(),
        card_types:vec![CardType::Artifact],legendary:false,subtypes:vec!["treasure".into()],
        colors:vec![],power:None,toughness:None,keywords:vec![],
        abilities:vec![fixture_ability(format!("{token_id}:mana:0"),AbilityKind::Activated { activation:mana },vec![],vec![])],
    };
    let mut equipment = card(EQUIPMENT,"Combat equipment",CardType::Artifact,ManaColor::Colorless);
    equipment.subtypes = vec!["equipment".into()];
    let mut equip = ActivationSpec::from_v1(ManaColor::White);
    equip.cost.mana = fixed_cost(1);
    equip.cost.tap_source = false;
    equip.result = ActivationResult::Stack;
    equip.timing = ActivationTiming::Sorcery;
    equipment.abilities.push(fixture_ability(format!("{EQUIPMENT}:equip"),
        AbilityKind::Activated { activation:equip },
        vec![TargetRequirement::Object { predicate:ObjectPredicate {
            zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],
            controller:ControllerRelation::ContextController,..Default::default()
        }}],vec![Operation::AttachSource { target:0 }]));
    equipment.abilities.push(fixture_ability(ability,AbilityKind::Triggered {
        event:TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield,timing:Timing::EquippedCombatDamageToPlayer,
            cardinality:Cardinality::EachMember,limit:None,intervening:None,
        }),
    },vec![],vec![Operation::ChooseCreatureType { excluded:None,
        effect:CreatureTypeChoiceEffect::TreasureForControlledCreatures { token:token_id.clone() },
    }]));
    let mut invalid = equipment.clone();
    invalid.abilities.last_mut().unwrap().kind = AbilityKind::Triggered {
        event:TriggerEvent::SelfEnteredBattlefield,
    };
    assert!(fixture_catalog_v6_with_tokens(vec![invalid],vec![token.clone()]).is_err());
    let mut malformed_derivative = token.clone();
    malformed_derivative.abilities[0].id = format!("{token_id}:mana");
    assert!(fixture_catalog_v6_with_tokens(vec![equipment.clone()],vec![malformed_derivative]).is_err());
    let mut striker = card(ELVES,"Elf attacker",CardType::Creature,ManaColor::Green);
    striker.subtypes = vec!["elf".into()];
    striker.keywords = vec![Keyword::Haste];
    let mut other = card(OTHER,"Other Elf",CardType::Creature,ManaColor::Green);
    other.subtypes = vec!["elf".into()];
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![equipment,striker,other,
        card(PLAINS,"Plains",CardType::Land,ManaColor::White)],vec![token]).unwrap());
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog),Fixture {
        game_id:"equipped-type-treasure".into(),seed:5,first_player:A,config:GameConfig::default(),
        players:[A,B].map(|seat|FixturePlayer { label:format!("Pilot {}",seat.0),life:40 }).to_vec(),
        cards:vec![fixture_card(EQUIPMENT,A,Zone::Battlefield),fixture_card(ELVES,A,Zone::Battlefield),
            fixture_card(OTHER,A,Zone::Battlefield),fixture_card(OTHER,B,Zone::Battlefield),
            fixture_card(PLAINS,A,Zone::Battlefield)],
    }).unwrap();
    let attacker = stable_object(&game,ELVES);
    let attach = command(&game,A,|action| matches!(action,Action::Activate { ability,.. } if ability.ends_with(":equip")),
        vec![target(Target::Object { object:attacker })]);
    game.submit(&attach).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let advance = |game:&mut Game,wanted:Action| {
        for _ in 0..48 {
            let seat = game.decision_owner().unwrap();
            let offer = decision(game,seat);
            if offer.offers.iter().any(|offer| offer.action==wanted) { return; }
            if offer.offers.iter().any(|offer| offer.action==Action::DeclareBlockers) {
                let empty = command(game,seat,|action| *action==Action::DeclareBlockers,vec![]);
                game.submit(&empty).unwrap();
            } else { pass(game,seat); }
        }
        panic!("did not reach advertised combat or choice");
    };
    advance(&mut game,Action::DeclareAttackers);
    let attack = command(&game,A,|action| *action==Action::DeclareAttackers,
        vec![choice(&declaration_slot_id(attacker),vec![ChoiceValue::Target { target:Target::Player { seat:B } }])]);
    game.submit(&attack).unwrap();
    advance(&mut game,Action::Choose);
    let mut restored = Game::restore(catalog,game.snapshot()).unwrap();
    let select = |name:&str| command(&restored,A,|action| *action==Action::Choose,
        vec![choice("choose_creature_type",vec![ChoiceValue::Option { id:name.into() }])]);
    let wrong = select("equipment");
    let valid = select("elf");
    reject_unchanged(&mut restored,&wrong,ErrorCode::InvalidSelection);
    reject_unchanged(&mut restored,&Command { pilot:B,..valid.clone() },ErrorCode::ForeignPilot);
    let answer = restored.submit(&valid).unwrap();
    assert_eq!(restored.state.battlefield().filter(|card| card.definition==token_id && card.controller==A).count(),2);
    assert!(answer.events.iter().any(|event| matches!(&event.kind,events::EventKind::Scheduler(
        crate::game::scheduler::SchedulerEvent::CreatureSubtypeChosen { actor:A,subtype,.. }
    ) if subtype=="elf")));
}

#[test]
fn derivative_equipment_pays_from_its_token_and_taps_only_the_defending_players_creature() {
    use crate::game::artifacts::object_predicate::ControllerSeatBinding;
    use crate::game::artifacts::continuous::ContinuousModifier;
    use crate::game::events::{AttackSubject, SubjectRelation, ZoneTiming};
    use crate::game::layers::Modifier;
    use crate::game::state::AttachmentTarget;

    const CREATOR: &str = "a912707a-c149-4920-a19f-f2eb8628db28";
    let parent = format!("{CREATOR}:trigger:front:n1");
    let token_id = format!("token:{parent}:0");
    let creature = ObjectPredicate { zones:vec![Zone::Battlefield],
        types_all:vec![CardType::Creature], ..Default::default() };
    let mut equip = ActivationSpec::from_v1(ManaColor::White);
    equip.cost.mana = fixed_cost(2);
    equip.cost.tap_source = false;
    equip.result = ActivationResult::Stack;
    equip.timing = ActivationTiming::Sorcery;
    let token = TokenDefinition {
        id:token_id.clone(), parent_card:CREATOR.into(), parent_ability:parent.clone(),
        instruction_path:None,definition_sha256:String::new(),name:"Attack Equipment".into(),
        card_types:vec![CardType::Artifact],legendary:true,subtypes:vec!["equipment".into()],
        colors:vec![ManaColor::White],power:None,toughness:None,keywords:vec![],
        abilities:vec![
            fixture_ability(format!("{token_id}:static:0"),AbilityKind::Continuous { modifier:ContinuousModifier {
                recipients:RecipientBinding::AttachedObject {predicate:creature.clone()},
                modifier:Modifier {power:2,toughness:0,..Default::default()},
            } },vec![],vec![]),
            fixture_ability(format!("{token_id}:activated:1"), AbilityKind::Activated {activation:equip},
                vec![TargetRequirement::Object {predicate:ObjectPredicate {
                    controller:ControllerRelation::ContextController,..creature.clone()
                }}],vec![Operation::AttachSource {target:0}]),
            fixture_ability(format!("{token_id}:attack:2"),AbilityKind::Triggered {
                event:TriggerEvent::Subscription(Subscription {
                    source:SourceRoster::Battlefield,cardinality:Cardinality::EachMember,limit:None,intervening:None,
                    timing:Timing::Attack {subject:AttackSubject::SealedAttachedCreature},
                }),
            },vec![TargetRequirement::Object {predicate:ObjectPredicate {
                controller_seat:Some(ControllerSeatBinding::DefendingPlayer),..creature.clone()
            }}],vec![Operation::TapTarget {target:0}]),
        ],
    };
    let mut creator = card(CREATOR,"Token creator",CardType::Creature,ManaColor::White);
    creator.abilities.push(fixture_ability(parent,AbilityKind::Triggered {
        event:TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield,cardinality:Cardinality::EachMember,limit:None,intervening:None,
            timing:Timing::Zone {transition:ZoneTiming::Dies,subject:SubjectRelation::Source,predicate:creature,
                token:None,mana_value_at_most:None,equipped:None},
        }),
    },vec![],vec![Operation::CreateToken {
        token:token_id.clone(),count:1,recipient:None,tapped:false,attacking:false,cleanup:None,
    }]));
    let mut destroy = v6_card(BOLT,"Destroy the creator",CardType::Instant,ManaColor::Red,Some(fixed_cost(0)));
    destroy.abilities[0].targets = vec![TargetRequirement::Creature];
    destroy.abilities[0].instructions = vec![Operation::Destroy {target:0}];
    let mut attacker = card(ELVES,"Attacker",CardType::Creature,ManaColor::Green);
    attacker.keywords = vec![Keyword::Haste];
    let opposing = card(ISAMARU,"Defender",CardType::Creature,ManaColor::White);
    let land = card(PLAINS,"Plains",CardType::Land,ManaColor::White);
    let definitions = vec![creator, destroy, attacker, opposing, land];
    let mut bad = token.clone();
    bad.abilities[2].targets = vec![TargetRequirement::Creature];
    assert!(fixture_catalog_v6_with_tokens(definitions.clone(),vec![bad]).is_err());
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(definitions,vec![token]).unwrap());
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog),Fixture {
        game_id:"token-local-equip".into(),seed:3,first_player:A,config:GameConfig::default(),
        players:[A,B].map(|seat|FixturePlayer { label:format!("Pilot {}",seat.0),life:40 }).to_vec(),
        cards:vec![fixture_card(CREATOR,A,Zone::Battlefield),fixture_card(BOLT,A,Zone::Hand),
            fixture_card(ELVES,A,Zone::Battlefield),fixture_card(ISAMARU,B,Zone::Battlefield),
            fixture_card(PLAINS,A,Zone::Battlefield),fixture_card(PLAINS,A,Zone::Battlefield)],
    }).unwrap();
    let source=stable_object(&game,CREATOR);
    let attacker=stable_object(&game,ELVES);
    let defender=stable_object(&game,ISAMARU);
    let destroy=command(&game,A,|action| matches!(action,Action::Cast {..}),
        vec![target(Target::Object {object:source})]);
    game.submit(&destroy).unwrap();
    for _ in 0..2 { pass(&mut game,A); pass(&mut game,B); }
    let weapon=stable_object(&game,&token_id);
    let attach=command(&game,A,|action| matches!(action,Action::Activate { source,.. } if *source==weapon),
        vec![target(Target::Object {object:attacker})]);
    game.submit(&attach).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    assert_eq!(game.state.object(weapon).unwrap().attached_to,Some(AttachmentTarget::Object(attacker)));
    assert!(game.state.objects_in(A,Zone::Battlefield).iter()
        .filter_map(|id| game.state.card(*id))
        .filter(|card|card.definition==PLAINS).all(|card|card.tapped));

    for _ in 0..8 {
        if decision(&game,A).offers.iter().any(|offer|offer.action==Action::DeclareAttackers) {
            break;
        }
        pass(&mut game,A);
        pass(&mut game,B);
    }
    let attack=command(&game,A,|action|*action==Action::DeclareAttackers,
        vec![choice(&declaration_slot_id(attacker),vec![ChoiceValue::Target {target:Target::Player {seat:B}}])]);
    game.submit(&attack).unwrap();
    let select=|object|command(&game,A,|action|matches!(action,Action::ChooseTriggerTargets {..}),
        vec![target(Target::Object {object})]);
    let wrong=select(attacker);
    let right=select(defender);
    let before = snapshot(&game);
    assert!(game.submit(&wrong).is_err());
    assert_eq!(snapshot(&game), before);
    assert!(!game.state.object(defender).unwrap().tapped);
    let mut restored=Game::restore(catalog,game.snapshot()).unwrap();
    for game in [&mut game,&mut restored] {
        game.submit(&right).unwrap();
        pass(game,A); pass(game,B);
    }
    assert!(restored.state.object(defender).unwrap().tapped);
    assert_eq!(snapshot(&game),snapshot(&restored));
}
