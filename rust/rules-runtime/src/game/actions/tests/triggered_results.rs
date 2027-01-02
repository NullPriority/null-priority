#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::scheduler;
use super::*;

#[test]
fn own_creature_sacrifice_uses_departure_while_destruction_does_not_trigger() {
    use crate::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef, TriggerEvent, fixture_ability};
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};
    let hand=ApnapSelection {
        players:RecipientRef::Opponents,zone:ApnapZone::Hand,
        predicate:ObjectPredicate {zones:vec![Zone::Hand],..Default::default()},
        count:1,count_expr:None,alternative_discard:None,minimum:None,hidden:true,action:ApnapAction::Discard,
    };
    let mut creature=card(ELVES,"Self sacrifice trigger",CardType::Creature,ManaColor::Black);
    let predicate=ObjectPredicate {zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],..Default::default()};
    creature.abilities.push(fixture_ability(format!("{ELVES}:sacrificed"),AbilityKind::Triggered {
        event:TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield,cardinality:Cardinality::EachMember,limit:None,intervening:None,
            timing:Timing::Sacrificed {subject:SubjectRelation::Source,predicate:predicate.clone(),
                previous_controller:PlayerRelation::Controller,token:None,during_own_turn:false},
        }),
    },vec![],vec![
        Operation::ChooseCardsApnap {selection:hand},
        Operation::Draw {amount:1},
        Operation::GainLife {amount:2},
    ]));
    for sacrifice in [true,false] {
        let mut spell=card(BOLT,"Cause departure",CardType::Sorcery,ManaColor::Red);
        spell.mana_cost=Some(fixed_cost(0));
        if sacrifice {
            spell.abilities[0].instructions=vec![Operation::ChooseCardsApnap {selection:ApnapSelection {
                players:RecipientRef::Controller,zone:ApnapZone::Battlefield,predicate:predicate.clone(),
                count:1,count_expr:None,alternative_discard:None,minimum:None,hidden:false,action:ApnapAction::Sacrifice,
            }}];
        } else {
            spell.abilities[0].targets=vec![TargetRequirement::Creature];
            spell.abilities[0].instructions=vec![Operation::Damage {amount:5,target:0}];
        }
        let mut game=v6_game(vec![
            spell,creature.clone(),card(PLAINS,"Drawn land",CardType::Land,ManaColor::White),
            card(ISAMARU,"Opponent's card",CardType::Creature,ManaColor::White),
        ],vec![
            fixture_card(BOLT,A,Zone::Hand),fixture_card(ELVES,A,Zone::Battlefield),
            fixture_card(PLAINS,A,Zone::Library),fixture_card(ISAMARU,B,Zone::Hand),
        ]);
        let departed=stable_object(&game,ELVES);
        let discard=stable_object(&game,ISAMARU);
        let cast=command(&game,A,|action|matches!(action,Action::Cast { .. }),
            if sacrifice {vec![]} else {vec![target(Target::Object {object:departed})]});
        game.submit(&cast).unwrap();
        pass(&mut game,A);
        pass(&mut game,B);
        let reply=|game:&Game, pilot, object|{
            let action=decision(game,pilot);
            let slot=&action.offers[0].choices[0].id;
            command(game,pilot,|action|*action==Action::Choose,
                vec![choice(slot,vec![ChoiceValue::Target {target:Target::Object {object}}])])
        };
        if sacrifice {
            let choice=reply(&game,A,departed);
            game.submit(&choice).unwrap();
            pass(&mut game,A);
            pass(&mut game,B);
            let bad=reply(&game,B,departed);
            reject_unchanged(&mut game,&bad,ErrorCode::InvalidSelection);
            let picked=reply(&game,B,discard);
            let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
            assert_eq!(game.submit(&picked).unwrap().events,restored.submit(&picked).unwrap().events);
            assert_eq!(snapshot(&game),snapshot(&restored));
        }
        assert_eq!(game.state.card(departed.id).unwrap().zone,Zone::Graveyard);
        assert_eq!(game.state.player(A).unwrap().life,if sacrifice {42} else {40});
        assert_eq!(game.state.card(discard.id).unwrap().zone,if sacrifice {Zone::Graveyard} else {Zone::Hand});
    }
}

fn advance_to_scheduled_test_step(game:&mut Game, active:SeatId, step:crate::game::scheduler::Step) {
    for _ in 0..72 {
        let turn=crate::game::scheduler::turn(&game.state);
        if turn.active == active && turn.step == step { return; }
        let actor=game.decision_owner().unwrap();
        let view=decision(game,actor);
        let action=view.offers.iter().find(|offer| matches!(offer.action,
            Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers))
            .expect("ordinary advance decision").action.clone();
        let next=command(game,actor,|choice| *choice == action,vec![]);
        game.submit(&next).unwrap();
    }
    panic!("scheduled test did not reach its step");
}

fn scheduled_test_kind(step:crate::game::scheduler::Step, player:crate::game::artifacts::trigger::PlayerRelation) -> AbilityKind {
    use crate::game::artifacts::TriggerEvent;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    AbilityKind::Triggered { event:TriggerEvent::Subscription(Subscription {
        source:SourceRoster::Battlefield, cardinality:Cardinality::EachMember,limit:None,intervening:None,
        timing:Timing::Step { step,player:StepPlayer::Controller(player),only_first_postcombat_main:false },
    })}
}

#[test]
fn controller_end_step_blight_draws_before_one_untargeted_counter_choice() {
    use crate::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, CounterKind, RecipientRef, fixture_ability, trigger::PlayerRelation};
    use crate::game::scheduler::Step;
    let mut source=card(ISAMARU,"End-step blight source",CardType::Enchantment,ManaColor::Black);
    source.abilities.push(fixture_ability(format!("{ISAMARU}:trigger:front:n1"),
        scheduled_test_kind(Step::End,PlayerRelation::Controller),vec![],vec![
            Operation::Draw { amount:1 },
            Operation::ChooseCardsApnap { selection:ApnapSelection {
                players:RecipientRef::Controller,zone:ApnapZone::Battlefield,
                predicate:ObjectPredicate { zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],
                    controller:ControllerRelation::ContextController,..Default::default() },
                count:1,count_expr:None,alternative_discard:None,minimum:Some(1),hidden:false,
                action:ApnapAction::PlaceCounters { kind:CounterKind::MinusOneMinusOne,amount:1 },
            }},
        ]));
    let mut game=v6_game(vec![source,card(ELVES,"Controlled eligible",CardType::Creature,ManaColor::Green),
        card(BOLT,"Opponent creature fixture",CardType::Creature,ManaColor::Red),
        card(FOREST,"Forest",CardType::Land,ManaColor::Green)],vec![
        fixture_card(ISAMARU,A,Zone::Battlefield),fixture_card(ELVES,A,Zone::Battlefield),
        fixture_card(BOLT,B,Zone::Battlefield),fixture_card(FOREST,A,Zone::Library),
    ]);
    advance_to_scheduled_test_step(&mut game,A,Step::End);
    pass(&mut game,A);
    pass(&mut game,B);
    assert_eq!(game.state.objects_in(A,Zone::Hand).len(),1);
    let slot=decision(&game,A).offers.into_iter().find(|offer| offer.action == Action::Choose)
        .unwrap().choices.remove(0);
    let own=stable_object(&game,ELVES);
    let foreign=stable_object(&game,BOLT);
    let choose=|game:&Game, object| command(game,A,|action| *action == Action::Choose,
        vec![choice(&slot.id,vec![ChoiceValue::Target { target:Target::Object { object } }])]);
    let before=snapshot(&game);
    assert!(game.submit(&choose(&game,foreign)).is_err());
    assert_eq!(snapshot(&game),before);
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    let reply=choose(&game,own);
    assert_eq!(game.submit(&reply).unwrap().events,restored.submit(&reply).unwrap().events);
    assert_eq!(snapshot(&game),snapshot(&restored));
    assert_eq!(restored.state.counter_kind_count(own,CounterKind::MinusOneMinusOne).unwrap(),1);
    assert_eq!(restored.state.counter_kind_count(foreign,CounterKind::MinusOneMinusOne).unwrap(),0);
}

#[test]
fn controller_toughness_thresholds_apply_draw_untap_and_rounded_loss_in_order() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability, instruction::PublicDrawCount, trigger::PlayerRelation};
    use crate::game::artifacts::quantity::{EffectiveStat, PowerAggregateReduction, PublicCondition};
    use crate::game::events::InterveningCondition;
    use crate::game::scheduler::Step;
    for total in [9,10,20,40] {
        let mut source=card(ISAMARU,"Threshold source",CardType::Enchantment,ManaColor::White);
        let mut kind=scheduled_test_kind(Step::End,PlayerRelation::Controller);
        let AbilityKind::Triggered { event:TriggerEvent::Subscription(sub) }=&mut kind
        else { panic!("expected step trigger"); };
        sub.intervening=Some(InterveningCondition::Public {
            condition:PublicCondition::PublicPowerAggregateAtLeast {
                characteristic:EffectiveStat::Toughness,reduction:PowerAggregateReduction::Sum,minimum:10,
            },
        });
        let ability=format!("{ISAMARU}:trigger:front:n1");
        source.abilities.push(fixture_ability(ability.clone(),kind,vec![],
            vec![Operation::DrawByPublicCount { quantity:PublicDrawCount::ControllerToughnessThresholds }]));
        let mut creature=card(ELVES,"Toughness fixture",CardType::Creature,ManaColor::Green);
        creature.toughness=Some(total);
        let catalog=Arc::new(crate::game::artifacts::fixture_catalog_v6(vec![
            source,creature,card(FOREST,"Forest",CardType::Land,ManaColor::Green),
        ]).unwrap());
        let mut game=Game::from_checked_fixture(Arc::clone(&catalog),Fixture {
            game_id:format!("toughness-threshold-{total}"),seed:64,first_player:A,config:GameConfig::default(),
            players:vec![FixturePlayer { label:"Controller".into(),life:40 },
                FixturePlayer { label:"Opponent".into(),life:41 }],
            cards:vec![fixture_card(ISAMARU,A,Zone::Battlefield), FixtureCard {
                tapped:true,..fixture_card(ELVES,A,Zone::Battlefield)
            },fixture_card(FOREST,A,Zone::Library)],
        }).unwrap();
        advance_to_scheduled_test_step(&mut game,A,Step::End);
        let triggered=scheduler::stack(&game.state).last().is_some_and(|item|
            item.object.program.ability.as_deref() == Some(ability.as_str()));
        assert_eq!(triggered,total >= 10);
        if !triggered { continue; }
        let mut restored=Game::restore(catalog,game.snapshot()).unwrap();
        for seat in [A,B] { assert_eq!(pass(&mut game,seat).events,pass(&mut restored,seat).events); }
        assert_eq!(snapshot(&game),snapshot(&restored));
        assert_eq!(restored.state.objects_in(A,Zone::Hand).len(),1);
        let subject=stable_object(&restored,ELVES);
        assert_eq!(restored.state.object(subject).unwrap().tapped,total < 20);
        assert_eq!(restored.state.player(B).unwrap().life,if total >= 40 {20} else {41});
    }
}

#[test]
fn upkeep_least_power_untargeted_choice_denies_a_stronger_creature_and_restores() {
    use crate::game::artifacts::{fixture_ability, instruction::PublicObjectChoice, trigger::PlayerRelation};
    use crate::game::scheduler::Step;
    const LOW_A:&str="46000000-0000-4000-8000-000000002001";
    const LOW_B:&str="46000000-0000-4000-8000-000000002002";
    let mut source=card(ISAMARU,"Least power source",CardType::Enchantment,ManaColor::White);
    source.abilities.push(fixture_ability(format!("{ISAMARU}:trigger:front:n1"),
        scheduled_test_kind(Step::Upkeep,PlayerRelation::Controller),vec![],
        vec![Operation::ChoosePublicObject { choice:PublicObjectChoice::LeastPowerDestroy }]));
    let mut low_a=card(LOW_A,"Low A",CardType::Creature,ManaColor::Green);
    low_a.power=Some(-1);
    low_a.keywords.push(Keyword::Shroud);
    let mut low_b=card(LOW_B,"Low B",CardType::Creature,ManaColor::Green);
    low_b.power=Some(-1);
    let mut game=v6_game(vec![source,low_a,low_b,card(ELVES,"High",CardType::Creature,ManaColor::Green)],vec![
        fixture_card(ISAMARU,B,Zone::Battlefield),fixture_card(LOW_A,A,Zone::Battlefield),
        fixture_card(LOW_B,B,Zone::Battlefield),fixture_card(ELVES,A,Zone::Battlefield),
    ]);
    advance_to_scheduled_test_step(&mut game,B,Step::Upkeep);
    pass(&mut game,B);
    pass(&mut game,A);
    let public=|action:&Action| *action == Action::Choose;
    let pick=|game:&Game, object| command(game,B,public,vec![choice("choose_public_object",
        vec![ChoiceValue::Target { target:Target::Object { object } }])]);
    let strongest=stable_object(&game,ELVES);
    let low_a=stable_object(&game,LOW_A);
    let low_b=stable_object(&game,LOW_B);
    let before=snapshot(&game);
    assert!(game.submit(&pick(&game,strongest)).is_err());
    assert_eq!(snapshot(&game),before);
    let reply=pick(&game,low_a);
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    assert_eq!(game.submit(&reply).unwrap().events,restored.submit(&reply).unwrap().events);
    assert_eq!(snapshot(&game),snapshot(&restored));
    assert_eq!(restored.state.card(low_a.id).unwrap().zone,Zone::Graveyard);
    assert_eq!(restored.state.card(low_b.id).unwrap().zone,Zone::Battlefield);
}

#[test]
fn opposing_upkeep_sacrifice_offer_respects_payer_and_mandatory_fallback() {
    use crate::game::artifacts::{RecipientRef, fixture_ability, instruction::OptionalPaymentCost, trigger::PlayerRelation};
    use crate::game::scheduler::Step;
    let mut source=card(ISAMARU,"Upkeep sacrifice fixture",CardType::Enchantment,ManaColor::Red);
    source.abilities.push(fixture_ability(format!("{ISAMARU}:trigger:front:n1"),
        scheduled_test_kind(Step::Upkeep,PlayerRelation::Opponent),vec![],
        vec![Operation::OfferOptionalPayment {
            payer:RecipientRef::ContextPlayer,
            cost:OptionalPaymentCost::Sacrifice { amount:1, predicate:ObjectPredicate {
                zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],..Default::default()
            }},
            mandatory:false, then_body:vec![],
            else_body:vec![Operation::DamageTo { amount:2, recipient:RecipientRef::ContextPlayer }],
        }]));
    let mut game=v6_game(vec![source,card(ELVES,"Payer creature",CardType::Creature,ManaColor::Green),
        card(FOREST,"Forest",CardType::Land,ManaColor::Green)],vec![
        fixture_card(ISAMARU,A,Zone::Battlefield),fixture_card(ELVES,B,Zone::Battlefield),
        fixture_card(FOREST,B,Zone::Battlefield),
    ]);
    advance_to_scheduled_test_step(&mut game,B,Step::Upkeep);
    pass(&mut game,B);
    pass(&mut game,A);
    let pay=|game:&Game, object| command(game,B,|action| *action == Action::Choose,vec![
        choice("optional_payment",vec![ChoiceValue::Option { id:"pay".into() }]),
        choice("optional_payment_objects",vec![ChoiceValue::CostObject { object }]),
    ]);
    let before=snapshot(&game);
    let pay_without_objects=command(&game,B,|action|*action == Action::Choose,vec![
        choice("optional_payment",vec![ChoiceValue::Option { id:"pay".into() }]),
    ]);
    assert!(game.submit(&pay_without_objects).is_err());
    assert_eq!(snapshot(&game),before);
    let invalid=pay(&game,stable_object(&game,FOREST));
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game),before);
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    let creature=stable_object(&game,ELVES);
    let accept=pay(&game,creature);
    game.submit(&accept).unwrap();
    assert_eq!(game.state.card(creature.id).unwrap().zone,Zone::Graveyard);
    assert_eq!(game.state.player(B).unwrap().life,40);
    let decline=command(&restored,B,|action| *action == Action::Choose,vec![
        choice("optional_payment",vec![ChoiceValue::Option { id:"decline".into() }]),
    ]);
    restored.submit(&decline).unwrap();
    assert_eq!(restored.state.card(creature.id).unwrap().zone,Zone::Battlefield);
    assert_eq!(restored.state.player(B).unwrap().life,38);
    assert_eq!(restored.state.player(A).unwrap().life,40);
}

#[test]
fn aura_end_step_damage_uses_live_artifact_controller_after_source_departure() {
    use crate::game::artifacts::{AuraEnchant, attachment::enchant_predicate, fixture_ability, trigger::PlayerRelation};
    use crate::game::scheduler::Step;
    let mut aura=v6_card(ISAMARU,"Artifact controller Aura fixture",CardType::Enchantment,ManaColor::Red,Some(fixed_cost(0)));
    aura.subtypes=vec!["aura".into()];
    let enchant=AuraEnchant { ability:format!("{ISAMARU}:static:front:n1"),player:None,
        predicate:Some(enchant_predicate(CardType::Artifact, ControllerRelation::Any, true)) };
    aura.abilities[0].targets=vec![enchant.target_requirement()];
    aura.aura_enchant=Some(enchant);
    aura.abilities.push(fixture_ability(format!("{ISAMARU}:trigger:front:n2"),
        scheduled_test_kind(Step::End,PlayerRelation::Controller),vec![],
        vec![Operation::DamageSourceAttachmentController { amount:2, required_type:CardType::Artifact }]));
    let mut wrong = aura.clone();
    let invalid_enchant = wrong.aura_enchant.as_mut().unwrap();
    invalid_enchant.predicate.as_mut().unwrap().exclude_source = false;
    wrong.abilities[0].targets = vec![invalid_enchant.target_requirement()];
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong]).is_err());
    let mut removal=v6_card(BOLT,"Remove Aura fixture",CardType::Instant,ManaColor::Green,Some(fixed_cost(0)));
    removal.abilities[0].targets=vec![TargetRequirement::Object {
        predicate:ObjectPredicate { zones:vec![Zone::Battlefield],types_all:vec![CardType::Enchantment], ..Default::default() }
    }];
    removal.abilities[0].instructions=vec![Operation::Destroy { target:0 }];
    let mut game=v6_game(vec![aura,removal,card(ELVES,"Artifact host",CardType::Artifact,ManaColor::Blue)],vec![
        fixture_card(ISAMARU,A,Zone::Hand),fixture_card(BOLT,B,Zone::Hand),
        fixture_card(ELVES,B,Zone::Battlefield),
    ]);
    let host=stable_object(&game,ELVES);
    let cast=command(&game,A,|action| matches!(action,Action::Cast { .. }),
        vec![target(Target::Object { object:host })]);
    game.submit(&cast).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    advance_to_scheduled_test_step(&mut game,A,Step::End);
    pass(&mut game,A);
    let aura=stable_object(&game,ISAMARU);
    let remove=command(&game,B,|action| matches!(action,Action::Cast { .. }),
        vec![target(Target::Object { object:aura })]);
    game.submit(&remove).unwrap();
    pass(&mut game,B);
    pass(&mut game,A);
    assert_eq!(game.state.card(aura.id).unwrap().zone,Zone::Graveyard);
    let mut replay=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    for seat in [A,B] { assert_eq!(pass(&mut game,seat).events,pass(&mut replay,seat).events); }
    assert_eq!(snapshot(&game),snapshot(&replay));
    assert_eq!(replay.state.player(A).unwrap().life,40);
    assert_eq!(replay.state.player(B).unwrap().life,38);
}
use crate::game::artifacts::{ControllerRelation, Keyword};

#[test]
fn tapped_entry_trigger_uses_its_recorded_arrival_through_restore() {
    use crate::game::artifacts::{EntryRule, TriggerEvent, fixture_ability};
    use crate::game::events::{
        Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
    };
    let mut watcher = card(
        ELVES,
        "Arrival watcher",
        CardType::Creature,
        ManaColor::Green,
    );
    watcher.abilities.push(fixture_ability(
        format!("{ELVES}:untap_entrant"),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                cardinality: Cardinality::EachMember,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: crate::game::artifacts::ControllerRelation::ContextController,
                        tapped: Some(true),
                        ..Default::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::UntapTappedEntrant],
    ));
    for enters_tapped in [false, true] {
        let mut land = card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red);
        if enters_tapped {
            land.abilities.push(fixture_ability(
                format!("{MOUNTAIN}:entry"),
                AbilityKind::Entry {
                    rule: EntryRule::Tapped,
                },
                vec![],
                vec![],
            ));
        }
        let mut game = v6_game(
            vec![watcher.clone(), land],
            vec![
                fixture_card(ELVES, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Hand),
            ],
        );
        let play = command(
            &game,
            A,
            |action| matches!(action, Action::PlayLand { .. }),
            vec![],
        );
        game.submit(&play).unwrap();
        let arrived = stable_object(&game, MOUNTAIN);
        assert_eq!(game.state.object(arrived).unwrap().tapped, enters_tapped);
        assert_eq!(
            crate::game::scheduler::stack(&game.state).len(),
            usize::from(enters_tapped)
        );
        if enters_tapped {
            let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
            pass(&mut restored, A);
            pass(&mut restored, B);
            assert!(!restored.state.object(arrived).unwrap().tapped);
        }
    }
}

#[test]
fn self_cast_copy_requires_an_earlier_same_turn_cast_and_restores_its_receipt() {
    use crate::game::artifacts::instruction::{StackCopySource, StackCopyTargetMode};
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    use crate::game::scheduler::{StackKind, stack};
    let mut earlier = card(BOLT, "Earlier spell", CardType::Instant, ManaColor::Red);
    earlier.mana_cost = Some(fixed_cost(0));
    earlier.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut creature = card(
        ELVES,
        "Self copy spell",
        CardType::Creature,
        ManaColor::Green,
    );
    creature.mana_cost = Some(fixed_cost(0));
    creature.abilities.push(fixture_ability(
        format!("{ELVES}:copy"),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfSpellCastAfterPriorCast,
        },
        vec![],
        vec![Operation::CopyStackItem {
            source: StackCopySource::EventSpellCopySource,
            target_mode: StackCopyTargetMode::RetainTargetsOnly,
        }],
    ));
    let fixtures = vec![
        fixture_card(BOLT, A, Zone::Hand),
        fixture_card(ELVES, A, Zone::Hand),
    ];
    let setup = || v6_game(vec![earlier.clone(), creature.clone()], fixtures.clone());
    let cast = |game: &mut Game, id: &str| {
        let source = stable_object(game, id);
        let command = command(
            game,
            A,
            |action| matches!(action, Action::Cast { source: candidate, .. } if *candidate == source),
            vec![],
        );
        game.submit(&command).unwrap();
    };

    let mut first = setup();
    cast(&mut first, ELVES);
    assert_eq!(stack(&first.state).len(), 1);

    let mut second = setup();
    cast(&mut second, BOLT);
    pass(&mut second, A);
    pass(&mut second, B);
    cast(&mut second, ELVES);
    assert_eq!(stack(&second.state).len(), 2);
    assert_eq!(
        stack(&second.state).last().unwrap().object.kind,
        StackKind::TriggeredAbility
    );
    let mut restored = Game::restore(Arc::clone(&second.catalog), second.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    let slots = stack(&restored.state);
    assert_eq!(slots.len(), 2);
    assert!(
        slots
            .iter()
            .all(|item| item.object.kind == StackKind::Spell)
    );
    assert!(slots[1].is_copy);
}

#[test]
fn opponent_effect_discard_returns_the_exact_original_arrival() {
    use crate::game::artifacts::private_selection::ApnapZone;
    use crate::game::artifacts::{
        ApnapAction, ApnapSelection, RecipientRef, TriggerEvent, fixture_ability,
    };
    const DISCARD: &str = "aae5f099-6c78-420d-a932-eeccb7a72865";
    for owner in [A, B] {
        let mut discard = card(
            DISCARD,
            "Discard spell fixture",
            CardType::Sorcery,
            ManaColor::Black,
        );
        discard.mana_cost = Some(fixed_cost(0));
        discard.abilities[0].targets = vec![TargetRequirement::Player];
        discard.abilities[0].instructions = vec![Operation::ChooseCardsApnap {
            selection: ApnapSelection {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                zone: ApnapZone::Hand,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..Default::default()
                },
                count: 1,
                count_expr: None,
                minimum: None,
                hidden: true,
                alternative_discard: None,
                action: ApnapAction::Discard,
            },
        }];
        let mut subject = card(
            ELVES,
            "Discard return fixture",
            CardType::Creature,
            ManaColor::Green,
        );
        subject.abilities.push(fixture_ability(
            format!("{ELVES}:discard"),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfDiscardedByOpponentEffect,
            },
            vec![],
            vec![Operation::MoveEventCardToOwnerZone {
                destination: Zone::Hand,
                position: None,
                require_zone_change_counter: true,
            }],
        ));
        let mut game = v6_game(
            vec![discard, subject],
            vec![
                fixture_card(DISCARD, A, Zone::Hand),
                fixture_card(ELVES, owner, Zone::Hand),
            ],
        );
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Player { seat: owner })],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let pending = decision(&game, owner);
        let offer = pending
            .offers
            .iter()
            .find(|offer| offer.action == Action::Choose)
            .unwrap();
        let slot = &offer.choices[0];
        let discard = command(
            &game,
            owner,
            |action| *action == Action::Choose,
            vec![choice(&slot.id, vec![slot.options[0].clone()])],
        );
        game.submit(&discard).unwrap();
        if owner != A {
            assert_eq!(game.state.scheduler.stack.len(), 1);
            pass(&mut game, A);
            let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
            pass(&mut replay, B);
            pass(&mut game, B);
            assert_eq!(snapshot(&game), snapshot(&replay));
            assert_eq!(game.state.objects_in(owner, Zone::Hand).len(), 1);
        } else {
            assert!(game.state.scheduler.stack.is_empty());
            assert!(game.state.objects_in(owner, Zone::Hand).is_empty());
        }
    }
}

#[test]
fn shared_artifact_name_win_counts_the_largest_exact_group_through_commands() {
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::artifacts::quantity::{
        ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    };
    use crate::game::artifacts::recipient::RecipientRef;
    use crate::game::state::GameResult;
    const WIN: &str = "46000000-0000-4000-8000-0000000000a1";
    const GROUP: &str = "46000000-0000-4000-8000-0000000000a2";
    const OTHER: &str = "46000000-0000-4000-8000-0000000000a3";
    let mut spell = card(WIN, "Shared-name win", CardType::Sorcery, ManaColor::Blue);
    spell.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    spell.abilities[0].instructions = vec![Operation::Conditional {
        condition: EffectCondition::PublicCondition(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                reduction: QueryReduction::MaximumNameCount,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    controller: ControllerRelation::ContextController,
                    ..Default::default()
                },
            },
            minimum: 8,
        }),
        then_body: vec![Operation::WinGame {
            recipient: RecipientRef::Controller,
        }],
        else_body: Vec::new(),
    }];
    for count in [7, 8] {
        let mut cards = vec![
            fixture_card(WIN, A, Zone::Hand),
            fixture_card(OTHER, A, Zone::Battlefield),
        ];
        cards.extend((0..count).map(|_| fixture_card(GROUP, A, Zone::Battlefield)));
        cards.push(fixture_card(GROUP, B, Zone::Battlefield));
        let mut game = v6_game(
            vec![
                spell.clone(),
                card(
                    GROUP,
                    "Shared artifact",
                    CardType::Artifact,
                    ManaColor::Colorless,
                ),
                card(
                    OTHER,
                    "Other artifact",
                    CardType::Artifact,
                    ManaColor::Colorless,
                ),
            ],
            cards,
        );
        let source = stable_object(&game, WIN);
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source),
            vec![],
        );
        game.submit(&cast).unwrap();
        let mut saved = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            let reply = command(&game, seat, |action| *action == Action::Pass, vec![]);
            let events = game.submit(&reply).unwrap().events;
            assert_eq!(events, saved.submit(&reply).unwrap().events);
            if seat == B && count == 8 {
                assert!(matches!(events.last().map(|event| &event.kind),
                    Some(EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::GameEnded {
                        result: GameResult::Winner(A)
                    }))));
                assert_eq!(game.decision_owner(), None);
                assert_eq!(game.submit(&reply).unwrap_err().code, ErrorCode::TerminalGame);
            }
        }
        assert_eq!(snapshot(&game), snapshot(&saved));
        assert_eq!(
            game.state.result(),
            (count == 8).then_some(GameResult::Winner(A))
        );
        let replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        assert_eq!(snapshot(&replay), snapshot(&game));
    }
}

#[test]
fn trample_damage_cohort_creates_one_token_with_committed_batch_size() {
    use crate::game::artifacts::damage_filter::{
        DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation,
    };
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use crate::game::artifacts::{
        TokenDefinition, TriggerEvent, fixture_ability, fixture_catalog_v6_with_tokens,
    };
    use crate::game::combat::declaration_slot_id;
    const WATCH: &str = "46000000-0000-4000-8000-0000000000a4";
    const ATTACKER: &str = "46000000-0000-4000-8000-0000000000a5";
    let mut watcher = card(
        WATCH,
        "Trample watcher",
        CardType::Creature,
        ManaColor::Green,
    );
    let parent = format!("{WATCH}:trigger:damage");
    let token_id = format!("token:{parent}:0");
    let stat = AmountExpr::Captured(BoundAmountRef::CommittedEventAmount);
    watcher.abilities.push(fixture_ability(
        parent.clone(),
        AbilityKind::Triggered {
            event: TriggerEvent::DamageDealtFiltered {
                filter: DamageDealtFilter {
                    combat_only: Some(true),
                    recipient: DamageRecipientFilter::Player,
                    source_relation: DamageSourceRelation::ControlledBySourceController,
                    source_predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        keywords_all: vec![Keyword::Trample],
                        ..Default::default()
                    }),
                    ..Default::default()
                },
                batch: true,
                limit: None,
                intervening: None,
            },
        },
        vec![],
        vec![Operation::CreateTokenDynamicPT {
            token: token_id.clone(),
            amount: AmountExpr::Fixed(1),
            power_expr: Some(stat.clone()),
            toughness_expr: Some(stat),
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
        }],
    ));
    let mut attacker = card(
        ATTACKER,
        "Trampling creature",
        CardType::Creature,
        ManaColor::Green,
    );
    attacker.keywords = vec![Keyword::Trample, Keyword::Haste];
    let mut plain = card(
        ELVES,
        "Plain creature",
        CardType::Creature,
        ManaColor::Green,
    );
    plain.keywords.push(Keyword::Haste);
    let token = TokenDefinition {
        id: token_id.clone(),
        parent_card: WATCH.into(),
        parent_ability: parent.clone(),
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Damage-sized token".into(),
        card_types: vec![CardType::Creature],
        legendary: false,
        subtypes: vec!["dinosaur".into(), "beast".into()],
        colors: vec![ManaColor::Green],
        power: Some(0),
        toughness: Some(0),
        keywords: vec![Keyword::Trample],
        abilities: vec![],
    };
    let mut wrong = watcher.clone();
    let AbilityKind::Triggered {
        event: TriggerEvent::DamageDealtFiltered { batch, .. },
    } = &mut wrong.abilities[1].kind
    else {
        panic!("expected a batch trigger");
    };
    *batch = false;
    assert!(
        fixture_catalog_v6_with_tokens(
            vec![wrong, attacker.clone(), plain.clone()],
            vec![token.clone()]
        )
        .is_err()
    );
    let catalog = Arc::new(
        fixture_catalog_v6_with_tokens(vec![watcher, attacker, plain], vec![token]).unwrap(),
    );
    let mut game = Game::from_checked_fixture(
        Arc::clone(&catalog),
        Fixture {
            game_id: "trample-size-token".into(),
            seed: 90,
            config: GameConfig::default(),
            first_player: A,
            players: [A, B]
                .map(|seat| FixturePlayer {
                    label: format!("Seat {}", seat.0),
                    life: 40,
                })
                .to_vec(),
            cards: vec![
                fixture_card(WATCH, A, Zone::Battlefield),
                fixture_card(ELVES, A, Zone::Battlefield),
                fixture_card(ATTACKER, A, Zone::Battlefield),
                fixture_card(ATTACKER, A, Zone::Battlefield),
            ],
        },
    )
    .unwrap();
    let advance = |game: &mut Game, wanted: Action| {
        for _ in 0..36 {
            let actor = game.decision_owner().unwrap();
            if decision(game, actor)
                .offers
                .iter()
                .any(|offer| offer.action == wanted)
            {
                return;
            }
            pass(game, actor);
        }
        panic!("unreachable combat declaration");
    };
    advance(&mut game, Action::DeclareAttackers);
    let attacks = game
        .state
        .battlefield()
        .filter(|card| card.definition == ATTACKER || card.definition == ELVES)
        .map(|card| {
            choice(
                &declaration_slot_id(card.reference()),
                vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            )
        })
        .collect();
    game.submit(&command(
        &game,
        A,
        |action| *action == Action::DeclareAttackers,
        attacks,
    ))
    .unwrap();
    // No defending creatures are present, so the normal scheduler walks the
    // empty blocker window. The triggered token is still a normal stack item.
    for _ in 0..32 {
        if crate::game::scheduler::stack(&game.state)
            .last()
            .is_some_and(|item| item.object.program.ability.as_ref() == Some(&parent))
        {
            break;
        }
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor)
            .offers
            .iter()
            .any(|offer| offer.action == Action::DeclareBlockers)
        {
            game.submit(&command(
                &game,
                actor,
                |action| *action == Action::DeclareBlockers,
                vec![],
            ))
            .unwrap();
        } else {
            pass(&mut game, actor);
        }
    }
    assert_eq!(
        crate::game::scheduler::stack(&game.state)
            .last()
            .unwrap()
            .object
            .program
            .ability
            .as_ref(),
        Some(&parent)
    );
    assert_eq!(game.state.player(B).unwrap().life, 34);
    let journal = crate::game::events::journal(&game.state);
    let discoveries = journal.iter().filter_map(|row| match &row.kind {
        EventKind::TriggerDiscovered { occurrence } if occurrence.ability == parent => Some(occurrence),
        _ => None,
    }).collect::<Vec<_>>();
    let [discovery] = discoveries.as_slice() else { panic!("expected one damage-cohort discovery") };
    assert!(matches!(discovery.context, crate::game::events::TriggerContext::CombatHits {
        event, recipient: B,
    } if event == discovery.cause && matches!(crate::game::events::event_at(&game.state, event)
        .map(|row| &row.kind), Some(EventKind::Combat(
            crate::game::combat::CombatEvent::DamageCommitted { damage, .. },
        )) if damage.len() == 3)));

    let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    for _ in 0..2 {
        let actor = game.decision_owner().unwrap();
        assert_eq!(
            pass(&mut game, actor).events,
            pass(&mut restored, actor).events
        );
    }
    let tokens = game
        .state
        .battlefield()
        .filter(|card| card.definition == token_id)
        .map(|card| card.reference())
        .collect::<Vec<_>>();
    let [created] = tokens.as_slice() else {
        panic!("expected a single token for one damaged player");
    };
    let facts = crate::game::layers::current_characteristics(&game.state, &catalog, *created)
        .unwrap()
        .unwrap();
    assert_eq!((facts.power, facts.toughness), (Some(4), Some(4)));
    assert_eq!(snapshot(&game), snapshot(&restored));
}

#[test]
fn same_turn_entry_watcher_counts_a_two_type_entrant_once_and_ignores_casts() {
    use crate::game::artifacts::instruction::DelayedScheduleTiming;
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    const WATCH: &str = "a725db14-23f3-4c51-af79-2d21fdee5300";
    const ENTRANT: &str = "a725db14-23f3-4c51-af79-2d21fdee5301";
    let mut watch = card(
        WATCH,
        "Creature or enchantment entry watch",
        CardType::Instant,
        ManaColor::Red,
    );
    watch.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    watch.abilities[0].targets.clear();
    let child = format!("{}:delayed:0", watch.abilities[0].id);
    watch.abilities[0].instructions = vec![Operation::ScheduleDelayedTrigger {
        timing: DelayedScheduleTiming::SameTurnCreatureOrEnchantmentEntries,
        ability_id: child.clone(),
        bind_source: false,
        object_binding: None,
    }];
    watch.abilities.push(fixture_ability(
        child.clone(),
        AbilityKind::Triggered {
            event: TriggerEvent::DelayedBoundary,
        },
        vec![],
        vec![Operation::Draw { amount: 1 }],
    ));
    let mut entrant = card(
        ENTRANT,
        "Both entry types",
        CardType::Creature,
        ManaColor::Red,
    );
    entrant.card_types = vec![CardType::Creature, CardType::Enchantment];
    entrant.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    let mut no_entry = card(
        BOLT,
        "A resolved nonpermanent",
        CardType::Sorcery,
        ManaColor::Red,
    );
    no_entry.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    no_entry.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    no_entry.abilities[0].targets.clear();
    let mut game = v6_game(
        vec![
            watch,
            entrant,
            no_entry,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(WATCH, A, Zone::Hand),
            fixture_card(ENTRANT, A, Zone::Hand),
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Library),
        ],
    );
    let cast = |game: &Game, definition| {
        let selected = stable_object(game, definition);
        command(
            game,
            A,
            |action| matches!(action, Action::Cast { source, .. } if *source == selected),
            vec![],
        )
    };
    let action = cast(&game, WATCH);
    game.submit(&action).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let action = cast(&game, BOLT);
    let ignored = game.submit(&action).unwrap();
    assert!(
        !ignored
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::DelayedTriggerFired { .. }))
    );
    pass(&mut game, A);
    pass(&mut game, B);

    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let action = cast(&game, ENTRANT);
    let announcing = game.submit(&action).unwrap();
    assert!(
        !announcing
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::DelayedTriggerFired { .. }))
    );
    replay.submit(&action).unwrap();
    pass(&mut game, A);
    pass(&mut replay, A);
    let arrival = pass(&mut game, B);
    assert_eq!(arrival.events, pass(&mut replay, B).events);
    assert_eq!(
        arrival
            .events
            .iter()
            .filter(|event| matches!(event.kind, EventKind::DelayedTriggerFired { .. }))
            .count(),
        1
    );
    assert!(arrival.events.iter().any(
        |event| matches!(&event.kind, EventKind::TriggerDiscovered { occurrence }
        if occurrence.ability == child)
    ));
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.state.objects_in(A, Zone::Library).len(), 0);
    assert_eq!(
        game.state
            .card(stable_object(&game, MOUNTAIN).id)
            .unwrap()
            .zone,
        Zone::Hand
    );
}





#[test]
fn persistent_protection_animation_follows_its_exact_opponent_cast_through_restore() {
    use crate::game::artifacts::protection::ProtectionQuality;
    use crate::game::artifacts::quantity::{ConditionSubject, PublicCondition};
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    use crate::game::events::{Cardinality, InterveningCondition, SourceRoster, Subscription, Timing};

    for qualifies in [false, true] {
        let mut source = card(ISAMARU, "Protected animation", CardType::Enchantment, ManaColor::White);
        let mut timing = Timing::case_controller_nonlegendary_creature_cast();
        let Timing::SpellCast { predicate, .. } = &mut timing else { unreachable!() };
        predicate.controller = ControllerRelation::Opponent;
        predicate.legendary = None;
        source.abilities.push(fixture_ability(format!("{ISAMARU}:trigger:front:n1"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                cardinality: Cardinality::EachMember,
                timing,
                limit: None,
                intervening: Some(InterveningCondition::Public {
                    condition: PublicCondition::ObjectMatches {
                        subject: ConditionSubject::Source,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_all: vec![CardType::Enchantment],
                            ..Default::default()
                        },
                    },
                }),
            }) }, vec![], vec![Operation::ModifySourceCharacteristics {
                protection_color: Some(ManaColor::Red), base_power: Some(3), base_toughness: Some(4),
                card_types: Some(vec![CardType::Creature]), colors: None,
                subtypes: Some(vec!["gargoyle".into()]), keywords: vec![Keyword::Flying],
                retain_types: false, retain_creature_subtypes: false, remove_all_abilities: false,
                persistent: true,
            }]));
        let mut spell = card(BOLT, "Opposing ordinary cast",
            if qualifies { CardType::Creature } else { CardType::Instant }, ManaColor::Blue);
        spell.mana_cost = Some(fixed_cost(0));
        if !qualifies {
            spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        }
        let mut fixtures = vec![fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(BOLT, B, Zone::Hand)];
        if qualifies {
            // A creature spell requires the opponent's own main phase.
            fixtures.extend((0..4).map(|_| fixture_card(FOREST, B, Zone::Library)));
        }
        let mut game = v6_game(vec![source, spell, card(FOREST,"Forest",CardType::Land,ManaColor::Green)], fixtures);
        for _ in 0..48 {
            let actor = game.decision_owner().unwrap();
            if actor == B && decision(&game, B).offers.iter().any(|offer| matches!(offer.action, Action::Cast { .. })) {
                break;
            }
            let advance = command(&game, actor, |action| matches!(action,
                Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
            game.submit(&advance).unwrap();
        }
        let cast = command(&game, B, |action| matches!(action, Action::Cast { .. }), vec![]);
        game.submit(&cast).unwrap();
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), if qualifies { 2 } else { 1 });
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for actor in [B, A] {
            assert_eq!(pass(&mut game, actor).events, pass(&mut restored, actor).events);
        }
        assert_eq!(snapshot(&game), snapshot(&restored));
        let subject = stable_object(&game, ISAMARU);
        let facts = current_characteristics(&game.state, &game.catalog, subject).unwrap().unwrap();
        assert_eq!(facts.colors, [ManaColor::White]);
        if qualifies {
            assert_eq!(facts.types, [CardType::Creature]);
            assert_eq!((facts.power, facts.toughness), (Some(3), Some(4)));
            assert_eq!(facts.subtypes, ["gargoyle"]);
            assert!(facts.keywords.contains(&Keyword::Flying));
            assert_eq!(facts.protection, [ProtectionQuality::Color(ManaColor::Red)]);
        } else {
            assert_eq!(facts.types, [CardType::Enchantment]);
            assert!(facts.protection.is_empty());
        }
        Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }
}
