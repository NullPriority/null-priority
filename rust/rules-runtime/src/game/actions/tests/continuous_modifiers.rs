#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;

#[test]
fn player_protection_prevents_opposing_damage_and_preserves_the_owners_own_sources_after_restore() {
    use crate::game::artifacts::{PlayerTargetProtection,RecipientRef,fixture_ability};
    use crate::game::artifacts::attachment::{AuraEnchant,PlayerEnchant};
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::recipient::DamageBatch;
    use crate::game::state::AttachmentTarget;

    const PROVIDER: &str = "c03a6a58-c6ed-4f00-9583-ea46ebef9ab3";
    const TARGETED: &str = "cfec5d58-274a-4268-bd62-50ddcef1b0f9";
    const AURA: &str = "b9a1afca-1c1d-49d2-8d30-98580109bbca";
    let mut provider=card(PROVIDER,"Opponent protection fixture",CardType::Creature,ManaColor::White);
    provider.abilities.push(fixture_ability(format!("{PROVIDER}:static:front:n1"),
        AbilityKind::ControllerPlayerTargetProtection { protection:PlayerTargetProtection::ProtectionFromOpponents },
        vec![],vec![]));
    let mut area=v6_card(BOLT,"Damage all players",CardType::Instant,ManaColor::Red,Some(fixed_cost(0)));
    area.abilities[0].instructions=vec![Operation::DamageBatch {batch:DamageBatch {
        amount:AmountExpr::Fixed(1),recipients:vec![RecipientRef::AllPlayers]
    }}];
    let mut aimed=v6_card(TARGETED,"Damage target player",CardType::Instant,ManaColor::Red,Some(fixed_cost(0)));
    aimed.abilities[0].targets=vec![TargetRequirement::Player];
    aimed.abilities[0].instructions=vec![Operation::Damage {amount:1,target:0}];
    let mut aura=v6_card(AURA,"Player Aura",CardType::Enchantment,ManaColor::Red,Some(fixed_cost(0)));
    aura.subtypes=vec!["aura".into()];
    aura.aura_enchant=Some(AuraEnchant {
        ability:format!("{AURA}:static:front:n1"),predicate:None,player:Some(PlayerEnchant::Any),
    });
    aura.abilities[0].targets=vec![TargetRequirement::Player];
    let mut game=v6_game(vec![provider,area,aimed,aura],vec![
        fixture_card(PROVIDER,A,Zone::Battlefield),fixture_card(BOLT,B,Zone::Hand),
        fixture_card(TARGETED,B,Zone::Hand),fixture_card(TARGETED,A,Zone::Hand),
        fixture_card(AURA,B,Zone::Hand),
    ]);
    let area=stable_object(&game,BOLT);
    let opposing_aim=game.state.objects_in(B,Zone::Hand).iter().filter_map(|id|game.state.card(*id))
        .find(|card|card.definition==TARGETED).unwrap().reference();
    let own_aim=game.state.objects_in(A,Zone::Hand).iter().filter_map(|id|game.state.card(*id))
        .find(|card|card.definition==TARGETED).unwrap().reference();
    pass(&mut game,A);
    let aim=command(&game,B,|action|matches!(action,Action::Cast {source,..} if *source==opposing_aim),
        vec![target(Target::Player {seat:A})]);
    let before=snapshot(&game);
    assert!(game.submit(&aim).is_err());
    assert_eq!(snapshot(&game),before);
    let cast=command(&game,B,|action|matches!(action,Action::Cast {source,..} if *source==area),vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game,B);
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    pass(&mut game,A);
    pass(&mut restored,A);
    assert_eq!(snapshot(&game),snapshot(&restored));
    assert_eq!(restored.state.player(A).unwrap().life,40);
    assert_eq!(restored.state.player(B).unwrap().life,39);
    let own=command(&restored,A,|action|matches!(action,Action::Cast {source,..} if *source==own_aim),
        vec![target(Target::Player {seat:A})]);
    restored.submit(&own).unwrap();
    pass(&mut restored,A);
    pass(&mut restored,B);
    assert_eq!(restored.state.player(A).unwrap().life,39);

    let source=stable_object(&restored,AURA);
    let spec=restored.catalog.card(AURA).unwrap().aura_enchant.as_ref().unwrap();
    use crate::game::attachments::{AuraEntry,AuraEntryProgress,prepare_aura_entry};
    assert!(matches!(prepare_aura_entry(&restored.state,&restored.catalog,spec,source,B,AuraEntry::EffectPlayer(A)).unwrap(),
        AuraEntryProgress::NoEntry(_)));
    assert!(matches!(prepare_aura_entry(&restored.state,&restored.catalog,spec,source,B,AuraEntry::EffectPlayer(B)).unwrap(),
        AuraEntryProgress::Attach(attachment) if attachment.recipient==AttachmentTarget::Player(B)));
}

#[test]
fn nonowner_creature_effect_follows_the_source_controller_and_preserves_subtypes_after_restore() {
    use crate::game::artifacts::{Keyword, fixture_ability};
    use serde_json::json;

    const GRANTOR: &str = "ab8654a6-c678-4069-ae90-aaf7f6384087";
    const STOLEN: &str = "74464971-e826-468b-adbe-52890a23a56c";
    const OTHER: &str = "9b4eea52-0adc-4b96-8073-ab7bbb85bf23";
    let mut grantor = v6_card(GRANTOR, "Nonowner grant fixture", CardType::Creature, ManaColor::Black,
        Some(fixed_cost(0)));
    let kind = serde_json::from_value(json!({
        "kind":"qualified_continuous","modifier":{
            "base":{"recipients":{"kind":"battlefield","predicate":{"zones":["battlefield"],
                "types_all":["creature"], "controller":"context_controller", "controlled_by_nonowner":true}},
                "modifier":{"power":2,"toughness":2,"keywords":["menace","deathtouch"]}},
            "form_changes":[{"kind":"add_creature_subtype","subtype":"pirate"}]
        }
    })).unwrap();
    grantor.abilities.push(fixture_ability(format!("{GRANTOR}:static:front:n1"), kind, vec![], vec![]));
    let mut stolen = card(STOLEN, "Foreign creature", CardType::Creature, ManaColor::Green);
    stolen.subtypes = vec!["elf".into()];
    let mut foreign_under_our_control = fixture_card(STOLEN, B, Zone::Battlefield);
    foreign_under_our_control.controller = A;
    let mut enemy_controls_ours = fixture_card(OTHER, A, Zone::Battlefield);
    enemy_controls_ours.controller = B;
    let mut game = v6_game(vec![
        grantor, stolen, card(ELVES,"Owned creature",CardType::Creature,ManaColor::Green),
        card(OTHER,"Other controlled creature",CardType::Creature,ManaColor::Green),
    ], vec![fixture_card(GRANTOR,A,Zone::Hand), foreign_under_our_control,
        fixture_card(ELVES,A,Zone::Battlefield), enemy_controls_ours]);
    let stolen = stable_object(&game, STOLEN);
    let examine = |game: &Game, object| current_characteristics(&game.state, &game.catalog, object)
        .unwrap().unwrap();
    assert_eq!(examine(&game,stolen).power, Some(2));
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game,A);
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    pass(&mut game,B);
    pass(&mut restored,B);
    assert_eq!(snapshot(&restored),snapshot(&game));
    let facts=examine(&restored,stolen);
    assert_eq!((facts.power,facts.toughness),(Some(4),Some(4)));
    assert!(facts.subtypes.iter().any(|name| name=="elf"));
    assert!(facts.subtypes.iter().any(|name| name=="pirate"));
    assert!(facts.keywords.contains(&Keyword::Menace));
    assert!(facts.keywords.contains(&Keyword::Deathtouch));
    for id in [ELVES,OTHER] {
        let facts=examine(&restored,stable_object(&restored,id));
        assert_eq!((facts.power,facts.toughness),(Some(2),Some(2)));
        assert!(!facts.keywords.contains(&Keyword::Menace));
        assert!(!facts.subtypes.iter().any(|name| name=="pirate"));
    }
}

#[test]
fn combat_growth_rejects_opposing_targets_and_reads_live_toxic_after_restore() {
    use crate::game::artifacts::{ControllerRelation, TriggerEvent, fixture_ability};
    use crate::game::artifacts::instruction::CreatureModifierPlan;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::scheduler::Step;
    use serde_json::json;

    const GROWER: &str = "ccb404a0-ca2b-4e64-86fe-45d2a0b061bb";
    const OPPOSING: &str = "35883765-fb2b-4bf2-b6a3-22e4e531ac77";
    for toxic in [false,true] {
        let mut grower = card(GROWER,"Combat growth fixture",CardType::Creature,ManaColor::White);
        grower.abilities.push(fixture_ability(format!("{GROWER}:trigger:front:n1"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source:SourceRoster::Battlefield, cardinality:Cardinality::EachMember,
                limit:None, intervening:None,
                timing: Timing::Step {step:Step::BeginningCombat,
                    player:StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main:false},
            }) },
            vec![TargetRequirement::Object { predicate:ObjectPredicate {
                zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],
                controller:ControllerRelation::ContextController,..Default::default()
            }}],
            vec![Operation::ApplyCreatureModifierPlan { plan:CreatureModifierPlan::CombatGrowthIfToxic }],
        ));
        let mut host=card(ELVES,"Growth target",CardType::Creature,ManaColor::Green);
        if toxic {
            host.abilities.push(fixture_ability(format!("{ELVES}:static:front:n1"),
                serde_json::from_value(json!({"kind":"qualified_continuous","modifier":{
                    "base":{"recipients":{"kind":"source_object","predicate":{"zones":["battlefield"],
                        "types_all":["creature"]}},"modifier":{"power":0,"toughness":0}},
                    "granted_abilities":[{"kind":"toxic","value":1}]
                }})).unwrap(),vec![],vec![]));
        }
        let mut game=v6_game(vec![grower,host,card(OPPOSING,"Opposing creature",CardType::Creature,ManaColor::Black)],
            vec![fixture_card(GROWER,A,Zone::Battlefield),fixture_card(ELVES,A,Zone::Battlefield),
                fixture_card(OPPOSING,B,Zone::Battlefield)]);
        let host=stable_object(&game,ELVES);
        let opposing=stable_object(&game,OPPOSING);
        pass(&mut game,A);
        pass(&mut game,B);
        let choose=|object| command(&game,A,|action| matches!(action, Action::ChooseTriggerTargets { .. }),
            vec![target(Target::Object { object })]);
        let wrong=choose(opposing);
        let correct=choose(host);
        let unchanged=snapshot(&game);
        assert!(game.submit(&wrong).is_err());
        assert_eq!(snapshot(&game),unchanged);
        game.submit(&correct).unwrap();
        let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
        for game in [&mut game,&mut restored] {
            pass(game,A);
            pass(game,B);
        }
        assert_eq!(snapshot(&game),snapshot(&restored));
        let facts=current_characteristics(&restored.state,&restored.catalog,host).unwrap().unwrap();
        let expected=if toxic {4} else {3};
        assert_eq!((facts.power,facts.toughness),(Some(expected),Some(expected)));
    }
}

#[test]
fn regeneration_cohort_locks_only_controlled_creature_incarnations_and_restores() {
    let mut spell = card(
        BOLT,
        "Regenerate your creatures",
        CardType::Instant,
        ManaColor::Green,
    );
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].instructions = vec![Operation::RegenerateControlledCreatures];
    let mut game = v6_game(
        vec![
            spell,
            card(ELVES, "Creature", CardType::Creature, ManaColor::Green),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ],
    );
    let roster = game
        .state
        .objects_in(A, Zone::Battlefield)
        .iter()
        .filter_map(|id| {
            game.state
                .card(*id)
                .filter(|card| card.definition == ELVES)
                .map(|card| card.reference())
        })
        .collect::<std::collections::BTreeSet<_>>();
    let cmd = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cmd).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let grants = crate::game::events::journal(&game.state)
        .iter()
        .filter_map(|event| match &event.kind {
            EventKind::RegenerationSourceShieldCreated {
                subject,
                creator: A,
                controlled_creature: Some(facts),
                ..
            } if facts.reference == *subject => Some(*subject),
            _ => None,
        })
        .collect::<std::collections::BTreeSet<_>>();
    assert_eq!(grants, roster);
    assert_eq!(grants.len(), 2);
    assert!(Game::restore(Arc::clone(&game.catalog), game.snapshot()).is_ok());
}

#[test]
fn stat_shrink_exiles_only_the_live_resolving_target() {
    use crate::game::artifacts::instruction::CreatureModifierPlan;
    use crate::game::events::EventKind;
    const SHRINK: &str = "dd510ab3-2250-4f53-8731-130605381b67";
    let mut spell = card(
        SHRINK,
        "Shrink and exile fixture",
        CardType::Instant,
        ManaColor::Black,
    );
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].targets = vec![TargetRequirement::Creature];
    spell.abilities[0].instructions = vec![Operation::ApplyCreatureModifierPlan {
        plan: CreatureModifierPlan::ShrinkAndExileOnDeath { amount: 5 },
    }];
    let creature = card(
        ELVES,
        "Creature fixture",
        CardType::Creature,
        ManaColor::Green,
    );
    let mut game = v6_game(
        vec![spell, creature],
        vec![
            fixture_card(SHRINK, A, Zone::Hand),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
        ],
    );
    let [doomed, other]: [_; 2] = game
        .state
        .battlefield()
        .filter(|card| card.definition == ELVES)
        .map(|card| card.reference())
        .collect::<Vec<_>>()
        .try_into()
        .expect("fixture contains both elves");
    let declare = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: doomed })],
    );
    game.submit(&declare).unwrap();
    pass(&mut game, A);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let settled = pass(&mut game, B);
    assert_eq!(pass(&mut replay, B).events, settled.events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert!(
        settled
            .events
            .iter()
            .any(|row| matches!(row.kind, EventKind::ZoneChanged {
        from: Some(from), origin: Zone::Battlefield, destination: Zone::Exile, ..
    } if from == doomed))
    );
    assert!(game.state.object(other).is_ok());
    assert!(game.state.objects_in(B, Zone::Graveyard).is_empty());
}

#[test]
fn flying_spider_modifier_reads_the_live_creature_subtype() {
    use crate::game::artifacts::{Keyword, instruction::CreatureModifierPlan};
    const FLY: &str = "4993851c-be10-4468-bb07-ebdcf3870355";
    for (subtype, life) in [("Spider", 42), ("Insect", 40)] {
        let mut spell = card(FLY, "Flying fixture", CardType::Instant, ManaColor::White);
        spell.mana_cost = Some(fixed_cost(0));
        spell.abilities[0].targets = vec![TargetRequirement::Creature];
        spell.abilities[0].instructions = vec![Operation::ApplyCreatureModifierPlan {
            plan: CreatureModifierPlan::FlyingAndSpiderLife,
        }];
        let mut creature = card(
            ELVES,
            "Creature recipient",
            CardType::Creature,
            ManaColor::Green,
        );
        creature.subtypes = vec![subtype.into()];
        let mut game = v6_game(
            vec![spell, creature],
            vec![
                fixture_card(FLY, A, Zone::Hand),
                fixture_card(ELVES, B, Zone::Battlefield),
            ],
        );
        let recipient = stable_object(&game, ELVES);
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Object { object: recipient })],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let facts =
            crate::game::layers::current_characteristics(&game.state, &game.catalog, recipient)
                .unwrap()
                .unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(4), Some(4)));
        assert!(facts.has_keyword(Keyword::Flying));
        assert_eq!(game.state.player(A).unwrap().life, life);
    }
}

#[test]
fn all_subtypes_base_four_and_flying_preserve_separate_layers() {
    use crate::game::artifacts::{Keyword, instruction::CreatureModifierPlan};
    const SPELL: &str = "7eaec8cc-4631-484d-a218-3989acc148ea";
    let mut spell = card(
        SPELL,
        "Base characteristic fixture",
        CardType::Instant,
        ManaColor::Blue,
    );
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].targets = vec![TargetRequirement::Creature];
    spell.abilities[0].instructions = vec![Operation::ApplyCreatureModifierPlan {
        plan: CreatureModifierPlan::FlyingAndAllSubtypesBaseFour,
    }];
    let mut game = v6_game(
        vec![
            spell,
            card(ELVES, "Layer target", CardType::Creature, ManaColor::Green),
        ],
        vec![
            fixture_card(SPELL, A, Zone::Hand),
            fixture_card(ELVES, B, Zone::Battlefield),
        ],
    );
    let target_ref = stable_object(&game, ELVES);
    crate::game::layers::add_until_end_of_turn(
        &mut game.state,
        &game.catalog,
        target_ref,
        crate::game::layers::Modifier {
            power: 1,
            ..Default::default()
        },
    )
    .unwrap();
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: target_ref })],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let facts =
        crate::game::layers::current_characteristics(&game.state, &game.catalog, target_ref)
            .unwrap()
            .unwrap();
    assert_eq!((facts.power, facts.toughness), (Some(5), Some(4)));
    assert!(facts.all_creature_types && facts.has_keyword(Keyword::Flying));
    let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(snapshot(&restored), snapshot(&game));
}

#[test]
fn countered_protection_is_frozen_before_proliferate() {
    use crate::game::artifacts::{CounterKind, Keyword};
    use crate::game::events::{self, CounterDirection, ResolvedCounterLeg};
    const PROTECT: &str = "bbbe3d31-8f30-42a1-817e-95c29bf3eca0";
    let mut spell = card(
        PROTECT,
        "Countered protection fixture",
        CardType::Instant,
        ManaColor::Green,
    );
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].instructions = vec![
        Operation::ProtectCounteredPermanents,
        Operation::Proliferate,
    ];
    let artifact = card(
        STONE,
        "Countered permanent fixture",
        CardType::Artifact,
        ManaColor::Colorless,
    );
    let unmarked = card(
        ELVES,
        "Unmarked fixture",
        CardType::Creature,
        ManaColor::Green,
    );
    let mut game = v6_game(
        vec![spell, artifact, unmarked],
        vec![
            fixture_card(PROTECT, A, Zone::Hand),
            fixture_card(STONE, A, Zone::Battlefield),
            fixture_card(STONE, B, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
        ],
    );
    let marked: Vec<_> = game
        .state
        .battlefield()
        .filter(|card| card.definition == STONE)
        .map(|card| (card.controller, card.reference()))
        .collect();
    let own = marked.iter().find(|(seat, _)| *seat == A).unwrap().1;
    let foe = marked.iter().find(|(seat, _)| *seat == B).unwrap().1;
    let unmarked = stable_object(&game, ELVES);
    let before = events::prepare_resolved_counters(
        &game.state,
        [own, foe]
            .into_iter()
            .map(|object| ResolvedCounterLeg {
                object,
                counter: CounterKind::Charge,
                direction: CounterDirection::Place,
                amount: 1,
                cause: None,
            })
            .collect(),
    )
    .unwrap();
    events::commit_counters_with_catalog(&mut game.state, &game.catalog, before).unwrap();
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let select = command(
        &game,
        A,
        |action| *action == Action::Choose,
        vec![choice(
            "proliferate_subjects",
            vec![ChoiceValue::Target {
                target: Target::Object { object: foe },
            }],
        )],
    );
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    game.submit(&select).unwrap();
    replay.submit(&select).unwrap();
    assert_eq!(snapshot(&replay), snapshot(&game));
    assert_eq!(
        game.state.object(foe).unwrap().counters.get("charge"),
        Some(&2)
    );
    for (object, applies) in [(own, true), (foe, false), (unmarked, false)] {
        let facts =
            crate::game::layers::current_characteristics(&game.state, &game.catalog, object)
                .unwrap()
                .unwrap();
        assert_eq!(facts.has_keyword(Keyword::Hexproof), applies);
        assert_eq!(facts.has_keyword(Keyword::Indestructible), applies);
    }
}

#[test]
fn temporary_tap_bounce_requires_grant_and_resolves_after_source_leaves() {
    use crate::game::artifacts::temporary_activation;
    let mut grant = card(
        BOLT,
        "Temporary Bounce Fixture",
        CardType::Instant,
        ManaColor::Blue,
    );
    grant.mana_cost = Some(fixed_cost(0));
    let key = format!("{BOLT}:ability:granted:front:n1");
    grant.abilities[0].id = format!("{BOLT}:spell:front");
    grant.abilities[0].targets = vec![TargetRequirement::Creature];
    grant.abilities[0].instructions = vec![Operation::GrantTemporaryBounceActivation {
        ability: Box::new(temporary_activation::bounce(key.clone())),
    }];
    let response_id = "40000000-0000-0000-0000-000000000031";
    let mut response = card(
        response_id,
        "Response Fixture",
        CardType::Instant,
        ManaColor::Blue,
    );
    response.mana_cost = Some(fixed_cost(0));
    response.abilities[0].targets = vec![TargetRequirement::Creature];
    response.abilities[0].instructions = vec![Operation::ReturnToHand { target: 0 }];
    let mut game = v6_game(
        vec![
            grant,
            response,
            card(
                ISAMARU,
                "Bearer Fixture",
                CardType::Creature,
                ManaColor::White,
            ),
            card(
                ELVES,
                "Target Fixture",
                CardType::Creature,
                ManaColor::Green,
            ),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(response_id, A, Zone::Hand),
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(FOREST, B, Zone::Battlefield),
        ],
    );
    let source = stable_object(&game, ISAMARU);
    let recipient = stable_object(&game, ELVES);
    let land = stable_object(&game, FOREST);
    let granting_card = stable_object(&game, BOLT);
    let activate = |action: &Action| {
        matches!(action,
        Action::Activate { source: selected, ability } if *selected == source && *ability == key)
    };
    assert!(
        !decision(&game, A)
            .offers
            .iter()
            .any(|offer| activate(&offer.action))
    );

    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == granting_card),
        vec![target(Target::Object { object: source })],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();

    let before = snapshot(&game);
    let bad = command(
        &game,
        A,
        activate,
        vec![target(Target::Object { object: land })],
    );
    assert!(game.submit(&bad).is_err());
    assert_eq!(snapshot(&game), before);
    let paid = command(
        &game,
        A,
        activate,
        vec![target(Target::Object { object: recipient })],
    );
    let transition = game.submit(&paid).unwrap();
    assert!(game.state.object(source).unwrap().tapped);
    assert!(transition.events.iter().any(|row| matches!(&row.kind,
        EventKind::TapChanged { payment: Some(tap), .. } if tap.ability == key && tap.payer == A)));

    let response = stable_object(&game, response_id);
    let bounce_source = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == response),
        vec![target(Target::Object { object: source })],
    );
    game.submit(&bounce_source).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(game.state.object(source).is_err());

    let mut malformed = serde_json::to_value(game.snapshot()).unwrap();
    malformed["state"]["scheduler"]["stack"][0]["action_announcement"] = serde_json::Value::Null;
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(malformed).unwrap()
        )
        .is_err()
    );
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(game.state.object(recipient).is_err());
    assert!(
        game.state
            .cards()
            .any(|card| card.id == recipient.id && card.zone == Zone::Hand && card.owner == B)
    );
    assert!(game.state.object(land).is_ok());
}

#[test]
fn fifth_draw_hand_modifier_applies_once_to_source_and_own_drakes() {
    use crate::game::artifacts::quantity::{
        AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
    };
    use crate::game::artifacts::{ControllerRelation, trigger::PlayerRelation};
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};
    const DRAW: &str = "46000000-0000-4000-8000-0000000000a6";
    const SOURCE: &str = "46000000-0000-4000-8000-0000000000a7";
    const DRAKE: &str = "46000000-0000-4000-8000-0000000000a8";
    let mut draw = card(DRAW, "Draw five", CardType::Sorcery, ManaColor::Blue);
    draw.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    draw.abilities[0].instructions = vec![Operation::Draw { amount: 5 }];
    let mut source = card(
        SOURCE,
        "Drake observer",
        CardType::Creature,
        ManaColor::Blue,
    );
    source.subtypes = vec!["drake".into()];
    source.abilities.push(fixture_ability(
        format!("{SOURCE}:trigger:draw"),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Draw {
                    player: PlayerRelation::Controller,
                    ordinal: Some(5),
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::ModifySelectionDynamic {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                any_of: vec![
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        is_source: true,
                        ..Default::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        subtypes_all: vec!["drake".into()],
                        exclude_source: true,
                        ..Default::default()
                    },
                ],
                ..Default::default()
            },
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::ControllerHandCount,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..Default::default()
                    },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
            keywords: Vec::new(),
        }],
    ));
    let mut drake = card(DRAKE, "Another Drake", CardType::Creature, ManaColor::Blue);
    drake.subtypes = vec!["drake".into()];
    let mut cards = vec![
        fixture_card(DRAW, A, Zone::Hand),
        fixture_card(SOURCE, A, Zone::Battlefield),
        fixture_card(DRAKE, A, Zone::Battlefield),
        fixture_card(DRAKE, B, Zone::Battlefield),
    ];
    cards.extend((0..5).map(|_| fixture_card(PLAINS, A, Zone::Library)));
    let mut game = v6_game(
        vec![
            draw,
            source,
            drake,
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        ],
        cards,
    );
    let draw = stable_object(&game, DRAW);
    let cast = command(
        &game,
        A,
        |action| matches!(action,Action::Cast{source,..}if *source==draw),
        vec![],
    );
    game.submit(&cast).unwrap();
    for _ in 0..4 {
        let actor = game.decision_owner().unwrap();
        pass(&mut game, actor);
    }
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 5);
    for card in game.state.battlefield() {
        let facts = crate::game::layers::current_characteristics(
            &game.state,
            &game.catalog,
            card.reference(),
        )
        .unwrap()
        .unwrap();
        assert_eq!(facts.power, Some(if card.controller == A { 7 } else { 2 }));
        assert_eq!(facts.toughness, facts.power);
    }
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn drawn_card_anthem_counts_only_the_controllers_draws_after_restore() {
    use crate::game::artifacts::quantity::{QueryDomain, QueryReduction, TurnMetric, ZoneScope};
    use crate::game::artifacts::{ControllerRelation, fixture_ability};
    use serde_json::json;

    let mut anthem = card(
        COUNTERSPELL,
        "Draw anthem",
        CardType::Enchantment,
        ManaColor::Red,
    );
    let kind = serde_json::from_value(json!({
        "kind":"qualified_continuous","modifier":{
            "base":{"recipients":{"kind":"battlefield","predicate":{
                "zones":["battlefield"],"types_all":["creature"], "controller":ControllerRelation::ContextController
            }},"modifier":{"power":0,"toughness":0}},
            "quantity":{"quantity":{"domain":QueryDomain::TurnHistory(TurnMetric::CardsDrawn { scope: ZoneScope::Controller }),
                "predicate":{},"reduction":QueryReduction::Count},"power_per":1,"toughness_per":1}
        }
    })).unwrap();
    anthem.abilities.push(fixture_ability(
        format!("{COUNTERSPELL}:anthem"),
        kind,
        vec![],
        vec![],
    ));
    let mut draw = card(BOLT, "Draw two", CardType::Instant, ManaColor::Red);
    draw.abilities[0].instructions = vec![Operation::Draw { amount: 2 }];
    let mut game = v6_game(
        vec![
            anthem,
            draw,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(ELVES, "Friend", CardType::Creature, ManaColor::Green),
            card(ISAMARU, "Opponent", CardType::Creature, ManaColor::White),
        ],
        vec![
            fixture_card(COUNTERSPELL, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(BOLT, B, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, B, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Library),
            fixture_card(MOUNTAIN, A, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Library),
        ],
    );
    let friend = stable_object(&game, ELVES);
    let opponent = stable_object(&game, ISAMARU);
    let strength = |game: &Game, object| {
        let facts = current_characteristics(&game.state, &game.catalog, object)
            .unwrap()
            .unwrap();
        (facts.power, facts.toughness)
    };
    let cast =
        |game: &Game, actor| command(game, actor, |a| matches!(a, Action::Cast { .. }), vec![]);
    let first = cast(&game, A);
    game.submit(&first).unwrap();
    pass(&mut game, A);
    let second = cast(&game, B);
    game.submit(&second).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    assert_eq!(strength(&game, friend), (Some(2), Some(2)));
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut replay, seat).events, pass(&mut game, seat).events);
    }
    assert_eq!(strength(&replay, friend), (Some(4), Some(4)));
    assert_eq!(strength(&replay, opponent), (Some(2), Some(2)));
    Game::restore(Arc::clone(&replay.catalog), replay.snapshot()).unwrap();
}

#[test]
fn chosen_player_protection_denies_only_the_designated_seats_sources_after_restore() {
    use crate::game::artifacts::protection::ProtectionQuality;
    use crate::game::artifacts::{EntryRule, fixture_ability};
    use serde_json::json;

    let mut creature = card(
        ELVES,
        "Chosen player creature",
        CardType::Creature,
        ManaColor::White,
    );
    creature.abilities.push(fixture_ability(
        format!("{ELVES}:choose"),
        AbilityKind::Entry {
            rule: EntryRule::ChoosePlayer { count: 1 },
        },
        vec![],
        vec![],
    ));
    let kind = serde_json::from_value(json!({
        "kind":"qualified_continuous","modifier":{
            "base":{"recipients":{"kind":"source_object","predicate":{"zones":["battlefield"],"types_all":["creature"]}},
                "modifier":{"power":0,"toughness":0}},
            "protection":[ProtectionQuality::SourceEntryPlayer]
        }
    })).unwrap();
    creature.abilities.push(fixture_ability(
        format!("{ELVES}:protect"),
        kind,
        vec![],
        vec![],
    ));
    let mut forged = creature.clone();
    forged.abilities.remove(1);
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![forged]).is_err());
    let mut ping = card(BOLT, "Targeted damage", CardType::Instant, ManaColor::Red);
    ping.abilities[0].targets = vec![TargetRequirement::Creature];
    ping.abilities[0].instructions = vec![Operation::Damage {
        amount: 1,
        target: 0,
    }];
    let mut game = v6_game(
        vec![
            creature,
            ping,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        ],
        vec![
            fixture_card(ELVES, A, Zone::Hand),
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(BOLT, B, Zone::Hand),
            fixture_card(PLAINS, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, B, Zone::Battlefield),
        ],
    );
    // The protected creature is the only untargeted cast offered.
    let creature = stable_object(&game, ELVES);
    let play = command(
        &game,
        A,
        |a| matches!(a,Action::Cast { source, .. } if *source==creature),
        vec![],
    );
    game.submit(&play).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let choose = command(
        &replay,
        A,
        |a| *a == Action::Choose,
        vec![choice(
            "entry_player",
            vec![ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        )],
    );
    replay.submit(&choose).unwrap();
    let creature = stable_object(&replay, ELVES);
    assert_eq!(replay.state.chosen_player(creature), Some(B));
    let own_damage = command(
        &replay,
        A,
        |a| matches!(a, Action::Cast { .. }),
        vec![target(Target::Object { object: creature })],
    );
    replay.submit(&own_damage).unwrap();
    pass(&mut replay, A);
    assert!(
        !decision(&replay, B)
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Cast { .. }))
    );
    pass(&mut replay, B);
    assert_eq!(replay.state.object(creature).unwrap().marked_damage, 1);
    Game::restore(Arc::clone(&replay.catalog), replay.snapshot()).unwrap();
}

#[test]
fn chosen_color_protection_keeps_older_own_edges_but_denies_new_aura_after_restore() {
    use crate::game::artifacts::attachment::{AuraEnchant, creature_predicate};
    use crate::game::artifacts::protection::ProtectionQuality;
    use crate::game::artifacts::{ControllerRelation, EntryRule, fixture_ability};
    use crate::game::state::AttachmentTarget;
    use serde_json::json;

    const LATE: &str = "a6713775-e482-46ef-b6fa-ea5d519137de";
    let aura = |id: &str, name, color| {
        let mut definition = v6_card(id, name, CardType::Enchantment, color, Some(fixed_cost(0)));
        definition.subtypes = vec!["aura".into()];
        let enchant = AuraEnchant {
            ability: format!("{id}:static:front:n1"),
            predicate: Some(creature_predicate(ControllerRelation::Any, true)),
            player: None,
        };
        definition.abilities[0].targets = vec![enchant.target_requirement()];
        definition.aura_enchant = Some(enchant);
        definition
    };
    let mut choice_aura = aura(COUNTERSPELL, "Color granting Aura", ManaColor::White);
    choice_aura.abilities.push(fixture_ability(
        format!("{COUNTERSPELL}:choose"),
        AbilityKind::Entry {
            rule: EntryRule::ChooseColor,
        },
        vec![],
        vec![],
    ));
    let effect = serde_json::from_value(json!({
        "kind":"qualified_continuous","modifier":{
            "base":{"recipients":{"kind":"attached_object","predicate":{"zones":["battlefield"],"types_all":["creature"]}},
                "modifier":{"power":0,"toughness":0}},
            "protection":[ProtectionQuality::AttachedSourceChosenColorRetainExisting]
        }
    })).unwrap();
    choice_aura.abilities.push(fixture_ability(
        format!("{COUNTERSPELL}:protect"),
        effect,
        vec![],
        vec![],
    ));
    let mut game = v6_game(
        vec![
            aura(BOLT, "Older Aura", ManaColor::Blue),
            aura(LATE, "Later Aura", ManaColor::Blue),
            choice_aura,
            card(ELVES, "Host", CardType::Creature, ManaColor::Green),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(LATE, A, Zone::Hand),
            fixture_card(COUNTERSPELL, A, Zone::Hand),
            fixture_card(ELVES, A, Zone::Battlefield),
        ],
    );
    let host = stable_object(&game, ELVES);
    for id in [BOLT, COUNTERSPELL] {
        let source = stable_object(&game, id);
        let cast = command(
            &game,
            A,
            |a| matches!(a,Action::Cast {source: shown,..} if *shown==source),
            vec![target(Target::Object { object: host })],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
    }
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let choose = command(
        &replay,
        A,
        |a| *a == Action::Choose,
        vec![choice(
            "entry_color",
            vec![ChoiceValue::Option { id: "U".into() }],
        )],
    );
    let mut invalid_color = choose.clone();
    invalid_color.selection.choices[0].values = vec![ChoiceValue::Option { id: "C".into() }];
    let unchanged = snapshot(&replay);
    assert!(replay.submit(&invalid_color).is_err());
    assert_eq!(snapshot(&replay), unchanged);
    assert_eq!(game.submit(&choose).unwrap().events, replay.submit(&choose).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&replay));

    let older = stable_object(&replay, BOLT);
    let grant = stable_object(&replay, COUNTERSPELL);
    let late = stable_object(&replay, LATE);
    for attachment in [older, grant] {
        assert_eq!(
            replay.state.object(attachment).unwrap().attached_to,
            Some(AttachmentTarget::Object(host))
        );
    }
    let facts = current_characteristics(&replay.state, &replay.catalog, host)
        .unwrap()
        .unwrap();
    assert!(
        facts
            .protection
            .contains(&ProtectionQuality::Color(ManaColor::Blue))
    );
    assert!(
        !decision(&replay, A)
            .offers
            .iter()
            .any(|offer| matches!(offer.action,Action::Cast {source,..} if source==late))
    );
    Game::restore(Arc::clone(&replay.catalog), replay.snapshot()).unwrap();
}

#[test]
fn static_subtype_goad_requires_an_attack_without_inventing_a_goader() {
    use crate::game::artifacts::{Keyword, fixture_ability};
    use crate::game::combat::declaration_slot_id;
    use serde_json::json;

    let mut source = card(
        COUNTERSPELL,
        "Goad anthem",
        CardType::Creature,
        ManaColor::Green,
    );
    let kind=serde_json::from_value(json!({
        "kind":"qualified_continuous","modifier":{
            "base":{"recipients":{"kind":"battlefield","predicate":{"zones":["battlefield"],
                "types_all":["creature"],"subtypes_any":["tribble"]}},"modifier":{"power":1,"toughness":0}},
            "declaration_rules":[{"kind":"goaded_without_goader"}]
        }
    })).unwrap();
    source.abilities.push(fixture_ability(
        format!("{COUNTERSPELL}:goad"),
        kind,
        vec![],
        vec![],
    ));
    let mut creature = card(ELVES, "Tribble", CardType::Creature, ManaColor::White);
    creature.keywords.push(Keyword::Haste);
    creature.subtypes = vec!["tribble".into()];
    let mut game = v6_game(
        vec![
            source,
            creature,
            card(
                ISAMARU,
                "Unrelated creature",
                CardType::Creature,
                ManaColor::White,
            ),
        ],
        vec![
            fixture_card(COUNTERSPELL, B, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, A, Zone::Battlefield),
        ],
    );
    for _ in 0..12 {
        let owner = game.decision_owner().unwrap();
        if decision(&game, owner)
            .offers
            .iter()
            .any(|offer| offer.action == Action::DeclareAttackers)
        {
            break;
        }
        pass(&mut game, owner);
    }
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let creature = stable_object(&replay, ELVES);
    let unrelated = stable_object(&replay, ISAMARU);
    assert!(
        replay
            .state
            .is_goaded_including_attached(&replay.catalog, creature)
            .unwrap()
    );
    assert!(
        !replay
            .state
            .is_goaded_including_attached(&replay.catalog, unrelated)
            .unwrap()
    );
    assert!(
        replay
            .state
            .object(creature)
            .unwrap()
            .goad_designations()
            .is_empty()
    );
    assert_eq!(
        current_characteristics(&replay.state, &replay.catalog, creature)
            .unwrap()
            .unwrap()
            .power,
        Some(3)
    );
    let attacks = |a: &Action| *a == Action::DeclareAttackers;
    let skipped = command(&replay, A, attacks, vec![]);
    reject_unchanged(&mut replay, &skipped, ErrorCode::InvalidSelection);
    let declared = command(
        &replay,
        A,
        attacks,
        vec![choice(
            &declaration_slot_id(creature),
            vec![ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        )],
    );
    replay.submit(&declared).unwrap();
    Game::restore(Arc::clone(&replay.catalog), replay.snapshot()).unwrap();
}
