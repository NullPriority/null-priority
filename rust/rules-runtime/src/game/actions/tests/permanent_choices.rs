#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;

#[test]
fn opponent_lone_blocker_remains_a_live_declaration_rule_after_restore() {
    use crate::game::artifacts::{Keyword, instruction::PublicObjectChoice};
    use crate::game::combat::declaration_slot_id;
    const LATE: &str = "40000000-0000-0000-0000-000000030037";
    let mut spell=card(BOLT,"Block restriction",CardType::Sorcery,ManaColor::Red);
    spell.mana_cost=Some(fixed_cost(0));
    spell.abilities[0].targets=vec![TargetRequirement::OpponentPlayer];
    spell.abilities[0].instructions=vec![Operation::ChoosePublicObject { choice:PublicObjectChoice::OpponentLoneBlocker }];
    let mut late=card(LATE,"Late blocker",CardType::Creature,ManaColor::White);
    late.keywords=vec![Keyword::Flash];
    late.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{LATE}:flash"),
        AbilityKind::CastPermission {
            permission: crate::game::artifacts::CastPermission::PrintedFlash,
        },
        vec![],
        vec![],
    ));
    late.mana_cost=Some(fixed_cost(0));
    let mut game=v6_game(vec![
        spell,late,card(ELVES,"Attacker",CardType::Creature,ManaColor::Green),
        card(ISAMARU,"Candidate",CardType::Creature,ManaColor::White),
        card(COUNTERSPELL,"Other blocker",CardType::Creature,ManaColor::Blue),
    ],vec![
        fixture_card(BOLT,A,Zone::Hand),fixture_card(ELVES,A,Zone::Battlefield),
        fixture_card(ISAMARU,B,Zone::Battlefield),fixture_card(COUNTERSPELL,B,Zone::Battlefield),
        fixture_card(LATE,B,Zone::Hand),
    ]);
    let attacker=stable_object(&game,ELVES);
    let chosen=stable_object(&game,ISAMARU);
    let spell=command(&game,A,|action|matches!(action,Action::Cast { .. }),vec![target(Target::Player {seat:B})]);
    game.submit(&spell).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let reply=|object|command(&game,B,|action|*action==Action::Choose,
        vec![choice("choose_lone_blocker",vec![ChoiceValue::Target {target:Target::Object {object}}])]);
    let wrong=reply(attacker);
    let valid=reply(chosen);
    reject_unchanged(&mut game,&wrong,ErrorCode::InvalidSelection);
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    assert_eq!(game.submit(&valid).unwrap().events,restored.submit(&valid).unwrap().events);
    assert_eq!(snapshot(&game),snapshot(&restored));
    pass(&mut game,A);
    let cast=command(&game,B,|action|matches!(action,Action::Cast { .. }),vec![]);
    game.submit(&cast).unwrap();
    for _ in 0..20 {
        let seat=game.decision_owner().unwrap();
        if decision(&game,seat).offers.iter().any(|offer|offer.action==Action::DeclareAttackers) {break;}
        pass(&mut game,seat);
    }
    assert_eq!(game.state.object(stable_object(&game,LATE)).unwrap().zone,Zone::Battlefield);
    let attack=command(&game,A,|action|*action==Action::DeclareAttackers,
        vec![choice(&declaration_slot_id(attacker),vec![ChoiceValue::Target {target:Target::Player {seat:B}}])]);
    game.submit(&attack).unwrap();
    for _ in 0..20 {
        let seat=game.decision_owner().unwrap();
        if decision(&game,seat).offers.iter().any(|offer|offer.action==Action::DeclareBlockers) {break;}
        pass(&mut game,seat);
    }
    let offers=crate::game::combat::blocker_offers(&game.catalog,&game.state,B).unwrap();
    assert_eq!(offers.iter().map(|offer|offer.blocker).collect::<Vec<_>>(),vec![chosen]);
}

#[test]
fn controller_damage_redirect_requires_a_controlled_domain_and_keeps_its_exact_destination() {
    use crate::game::artifacts::instruction::PublicObjectChoice;
    const REDIRECT:&str="40000000-0000-0000-0000-000000030038";
    const OTHER:&str="40000000-0000-0000-0000-000000030039";
    let mut redirect=card(REDIRECT,"Protect controller",CardType::Instant,ManaColor::White);
    redirect.mana_cost=Some(fixed_cost(0));
    redirect.abilities[0].instructions=vec![Operation::ChoosePublicObject {choice:PublicObjectChoice::ControllerDamageRedirection}];
    let mut damage=card(BOLT,"Fixed damage",CardType::Instant,ManaColor::Red);
    damage.mana_cost=Some(fixed_cost(0));
    damage.abilities[0].targets=vec![TargetRequirement::AnyTarget];
    damage.abilities[0].instructions=vec![Operation::Damage {amount:1,target:0}];
    let mut game=v6_game(vec![
        redirect,damage,card(ELVES,"Chosen creature",CardType::Creature,ManaColor::Green),
        card(ISAMARU,"Foreign creature",CardType::Creature,ManaColor::White),
        card(OTHER,"Other creature",CardType::Creature,ManaColor::Green),
    ],vec![
        fixture_card(REDIRECT,A,Zone::Hand),fixture_card(BOLT,A,Zone::Hand),
        fixture_card(BOLT,A,Zone::Hand),fixture_card(BOLT,A,Zone::Hand),
        fixture_card(ELVES,A,Zone::Battlefield),fixture_card(ISAMARU,B,Zone::Battlefield),
        fixture_card(OTHER,A,Zone::Battlefield),
    ]);
    let chosen=stable_object(&game,ELVES);
    let foreign=stable_object(&game,ISAMARU);
    let other=stable_object(&game,OTHER);
    let announce=command(&game,A,|action|matches!(action,Action::Cast {ability,..} if ability.starts_with(REDIRECT)),vec![]);
    game.submit(&announce).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let invalid=public_object_entry_reply(&game,foreign);
    let valid=public_object_entry_reply(&game,chosen);
    reject_unchanged(&mut game,&invalid,ErrorCode::InvalidSelection);
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    assert_eq!(game.submit(&valid).unwrap().events,restored.submit(&valid).unwrap().events);
    assert_eq!(snapshot(&game),snapshot(&restored));
    for aim in [Target::Player {seat:A},Target::Object {object:other},Target::Player {seat:A}] {
        let cast=command(&game,A,|action|matches!(action,Action::Cast { .. }),vec![target(aim)]);
        game.submit(&cast).unwrap();
        pass(&mut game,A);
        pass(&mut game,B);
    }
    assert_eq!(game.state.card(chosen.id).unwrap().zone,Zone::Graveyard);
    assert_eq!(game.state.object(other).unwrap().zone,Zone::Battlefield);
    assert_eq!(game.state.player(A).unwrap().life,39);
}

#[test]
fn draw_two_then_return_land_or_discard_continues_from_its_bound_branch() {
    use crate::game::artifacts::{ApnapAction,ApnapSelection,ApnapZone,RecipientRef,instruction::PublicObjectChoice};
    let mut spell=card(BOLT,"Draw and land choice",CardType::Instant,ManaColor::Blue);
    spell.mana_cost=Some(fixed_cost(0));
    spell.abilities[0].instructions=vec![
        Operation::Draw {amount:2},
        Operation::ChooseOption {player:RecipientRef::Controller,target:None,options:vec![
            vec![Operation::ChooseCardsApnap {selection:ApnapSelection {
                players:RecipientRef::Controller,zone:ApnapZone::Hand,
                predicate:ObjectPredicate {zones:vec![Zone::Hand],..Default::default()},
                action:ApnapAction::Discard,count:1,count_expr:None,minimum:None,alternative_discard:None,hidden:true,
            }}],
            vec![Operation::ChoosePublicObject {choice:PublicObjectChoice::ControlledLandToHand}],
        ]},
    ];
    for return_land in [false,true] {
        let mut fixtures=vec![
            fixture_card(BOLT,A,Zone::Hand),fixture_card(ELVES,A,Zone::Library),
            fixture_card(ISAMARU,A,Zone::Library),fixture_card(MOUNTAIN,B,Zone::Battlefield),
        ];
        if return_land {fixtures.push(fixture_card(PLAINS,A,Zone::Battlefield));}
        let mut game=v6_game(vec![
            spell.clone(),card(ELVES,"First draw",CardType::Creature,ManaColor::Green),
            card(ISAMARU,"Other draw",CardType::Creature,ManaColor::White),
            card(PLAINS,"Controlled land",CardType::Land,ManaColor::White),
            card(MOUNTAIN,"Opposing land",CardType::Land,ManaColor::Red),
        ],fixtures);
        let cast=command(&game,A,|action|matches!(action,Action::Cast { .. }),vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game,A);
        pass(&mut game,B);
        assert_eq!(game.state.objects_in(A,Zone::Hand).len(),2);
        if return_land {
            let choose_land=command(&game,A,|action|*action==Action::Choose,
                vec![choice("choose_option",vec![ChoiceValue::Option {id:"1".into()}])]);
            game.submit(&choose_land).unwrap();
        }
        let controlled=stable_object(&game,if return_land {PLAINS}else{ELVES});
        let foreign=stable_object(&game,MOUNTAIN);
        let grant=decision(&game,A);
        let slot=&grant.offers[0].choices[0].id;
        let pick=|object|command(&game,A,|action|*action==Action::Choose,vec![
            choice(slot,vec![ChoiceValue::Target {target:Target::Object {object}}])
        ]);
        let bad=pick(foreign);
        let good=pick(controlled);
        reject_unchanged(&mut game,&bad,ErrorCode::InvalidSelection);
        let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
        assert_eq!(game.submit(&good).unwrap().events,restored.submit(&good).unwrap().events);
        assert_eq!(snapshot(&game),snapshot(&restored));
        assert_eq!(game.state.card(controlled.id).unwrap().zone,
            if return_land {Zone::Hand}else{Zone::Graveyard});
    }
}

#[test]
fn equipped_tap_choice_uses_live_attachment_and_restores_without_a_target() {
    use crate::game::artifacts::instruction::PublicObjectChoice;
    use crate::game::artifacts::{ControllerRelation, fixture_ability};
    const TOOL: &str = "40000000-0000-0000-0000-000000030005";
    let mut equipment = card(TOOL, "Attachment choice", CardType::Artifact, ManaColor::Colorless);
    equipment.subtypes = vec!["equipment".into()];
    let mut activation = ActivationSpec::from_v1(ManaColor::Colorless);
    activation.result = ActivationResult::Stack;
    activation.timing = ActivationTiming::Sorcery;
    activation.cost.mana = fixed_cost(0);
    activation.cost.tap_source = false;
    equipment.abilities.push(fixture_ability(format!("{TOOL}:equip"),
        AbilityKind::Activated { activation: activation.clone() },
        vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, ..Default::default()
        }}], vec![Operation::AttachSource { target: 0 }]));
    activation.timing = ActivationTiming::Priority;
    equipment.abilities.push(fixture_ability(format!("{TOOL}:tap"),
        AbilityKind::Activated { activation },
        vec![], vec![Operation::ChoosePublicObject { choice: PublicObjectChoice::EquippedCreatureTapState }]));
    let mut game = v6_game(vec![
        equipment, card(ELVES, "Attached creature", CardType::Creature, ManaColor::Green),
        card(ISAMARU, "Another creature", CardType::Creature, ManaColor::White),
    ], vec![
        fixture_card(TOOL, A, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(ISAMARU, A, Zone::Battlefield),
    ]);
    let host = stable_object(&game, ELVES);
    let other = stable_object(&game, ISAMARU);
    let toggle = |game: &Game| command(game, A, |action|
        matches!(action, Action::Activate { ability, .. } if ability.ends_with(":tap")), vec![]);
    game.submit(&toggle(&game)).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    let equip = command(&game, A, |action|
        matches!(action, Action::Activate { ability, .. } if ability.ends_with(":equip")),
        vec![target(Target::Object { object: host })]);
    game.submit(&equip).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    game.submit(&toggle(&game)).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let reply = |id: &str| command(&game, A, |action| *action == Action::Choose,
        vec![choice("choose_equipped_tap_state", vec![ChoiceValue::Option { id: id.into() }])]);
    let malformed = reply("other");
    let valid = reply("tap");
    let before = snapshot(&game);
    assert!(game.submit(&malformed).is_err());
    assert_eq!(snapshot(&game), before);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(game.submit(&valid).unwrap().events, restored.submit(&valid).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert!(game.state.object(host).unwrap().tapped);
    assert!(!game.state.object(other).unwrap().tapped);
}

fn public_object_entry_reply(game: &Game, object: ObjectRef) -> Command {
    command(game, A, |action| *action == Action::Choose,
        vec![choice("choose_public_object", vec![ChoiceValue::Target {
            target: Target::Object { object },
        }])])
}

#[test]
fn greatest_power_choices_use_live_negative_power_and_restore_before_movement() {
    use crate::game::artifacts::{CounterKind, EntryRule, TriggerEvent, fixture_ability};
    use crate::game::artifacts::entry::IntrinsicCounterType;
    use crate::game::artifacts::instruction::PublicObjectChoice;
    const SOURCE: &str = "40000000-0000-0000-0000-000000030001";
    const WEAK: &str = "40000000-0000-0000-0000-000000030002";
    for exile in [false, true] {
        let kind = if exile { CardType::Enchantment } else { CardType::Creature };
        let mut source = card(SOURCE, "Public choice source", kind, ManaColor::Green);
        let event = if exile {
            source.subtypes = vec!["saga".into()];
            source.abilities.push(fixture_ability(
                format!("{SOURCE}:lore"), AbilityKind::Entry { rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Lore, amount: 1, required_type: Some(IntrinsicCounterType::Saga),
                }}, vec![], vec![],
            ));
            TriggerEvent::SagaChapter { chapter: 1 }
        } else { TriggerEvent::SelfEnteredBattlefield };
        source.abilities.push(fixture_ability(
            format!("{SOURCE}:trigger"), AbilityKind::Triggered { event },
            if exile { vec![TargetRequirement::OpponentPlayer] } else { vec![] },
            vec![Operation::ChoosePublicObject { choice: if exile {
                PublicObjectChoice::GreatestPowerExileTargetOpponent
            } else {
                PublicObjectChoice::GreatestPowerDestroyEachOpponent
            }}],
        ));
        let mut top = card(ELVES, "First tied creature", CardType::Creature, ManaColor::Green);
        let mut tied = card(ISAMARU, "Second tied creature", CardType::Creature, ManaColor::White);
        let mut weak = card(WEAK, "Lower power", CardType::Creature, ManaColor::White);
        top.power = Some(-1);
        tied.power = Some(-1);
        weak.power = Some(-2);
        let mut game = v6_game(vec![source, top, tied, weak,
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ], vec![
            fixture_card(SOURCE, A, Zone::Hand),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
            fixture_card(WEAK, B, Zone::Battlefield),
        ]);
        let source = stable_object(&game, SOURCE);
        let chosen = stable_object(&game, ISAMARU);
        let other_tied = stable_object(&game, ELVES);
        let ineligible = stable_object(&game, WEAK);
        let cast = command(&game, A, |action|
            matches!(action, Action::Cast { source: offered, .. } if *offered == source), vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        if exile {
            let aim = command(&game, A, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
                vec![target(Target::Player { seat: B })]);
            game.submit(&aim).unwrap();
        }
        pass(&mut game, A);
        pass(&mut game, B);
        let invalid = public_object_entry_reply(&game, ineligible);
        let reply = public_object_entry_reply(&game, chosen);
        let before = snapshot(&game);
        assert!(game.submit(&invalid).is_err());
        assert_eq!(snapshot(&game), before);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert_eq!(game.state.card(chosen.id).unwrap().zone, if exile { Zone::Exile } else { Zone::Graveyard });
        assert_eq!(game.state.object(other_tied).unwrap().zone, Zone::Battlefield);
        assert_eq!(game.state.object(ineligible).unwrap().zone, Zone::Battlefield);
    }
}

#[test]
fn loyalty_public_exile_return_rejects_other_owners_and_restores_exact_choice() {
    use crate::game::artifacts::entry::IntrinsicCounterType;
    use crate::game::artifacts::instruction::PublicObjectChoice;
    use crate::game::artifacts::{ActivationAccess, CounterKind, EntryRule, fixture_ability};

    const WALKER: &str = "40000000-0000-0000-0000-000000030003";
    const ARTIFACT: &str = "40000000-0000-0000-0000-000000030004";
    let mut walker = card(WALKER, "Exile return", CardType::Planeswalker, ManaColor::Blue);
    walker.mana_cost = Some(fixed_cost(0));
    walker.abilities.push(fixture_ability(format!("{WALKER}:entry"), AbilityKind::Entry {
        rule: EntryRule::IntrinsicCounter {
            counter: CounterKind::Loyalty, amount: 3, required_type: Some(IntrinsicCounterType::Planeswalker),
        },
    }, vec![], vec![]));
    walker.abilities.push(fixture_ability(format!("{WALKER}:return"), AbilityKind::Activated {
        activation: ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Sorcery,
            cost: ActivationCost {
                mana: fixed_cost(0), tap_source: false, untap_source: false, sacrifice_source: false,
                exile_source: false, discard_source: false, life_payment: 0, energy_payment: 0,
                loyalty_delta: Some(-2), crew_power: None, selected_cost: None, station: None,
            },
            result: ActivationResult::Stack, spend_restriction: None, requirements: Default::default(),
        },
    }, vec![], vec![Operation::ChoosePublicObject {
        choice: PublicObjectChoice::OwnedFaceUpArtifactToHand,
    }]));
    let mut nonartifact_spell = card(BOLT, "Exiled nonartifact", CardType::Instant, ManaColor::Red);
    nonartifact_spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut game = v6_game(vec![
        walker, card(ARTIFACT, "Exiled artifact", CardType::Artifact, ManaColor::Colorless),
        nonartifact_spell,
    ], vec![
        fixture_card(WALKER, A, Zone::Hand),
        fixture_card(ARTIFACT, A, Zone::Exile),
        fixture_card(ARTIFACT, B, Zone::Exile),
        fixture_card(BOLT, A, Zone::Exile),
    ]);
    let pick = |seat| game.state.cards().find(|card| card.definition == ARTIFACT && card.owner == seat)
        .unwrap().reference();
    let own = pick(A);
    let foreign = pick(B);
    let nonartifact = stable_object(&game, BOLT);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let activation = command(&game, A, |action| matches!(action, Action::Activate { .. }), vec![]);
    game.submit(&activation).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let before = snapshot(&game);
    for object in [foreign, nonartifact] {
        let invalid = public_object_entry_reply(&game, object);
        assert!(game.submit(&invalid).is_err());
        assert_eq!(snapshot(&game), before);
    }
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let reply = public_object_entry_reply(&game, own);
    assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.card(own.id).unwrap().zone, Zone::Hand);
    assert_eq!(game.state.object(foreign).unwrap().zone, Zone::Exile);
}

#[test]
fn priced_mode_protects_only_chosen_controlled_creature_before_sweep() {
    use crate::game::artifacts::cost::ModeManaPriceSpec;
    use crate::game::artifacts::instruction::PublicObjectChoice;
    use crate::game::artifacts::ModeDefinition;
    use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    use crate::game::artifacts::{ModeId, RecipientRef};

    let mut spell = card(BOLT, "Priced public choice", CardType::Instant, ManaColor::Red);
    let ability = &mut spell.abilities[0];
    ability.mode_count = None;
    ability.min_modes = Some(1);
    ability.max_modes = Some(2);
    ability.costs = Some(CostSpec { mode_mana_prices: Some(ModeManaPriceSpec {
        mode_costs: vec![fixed_cost(1),fixed_cost(1)], max_modes: 2,
    }), ..Default::default() });
    ability.modes = vec![
        ModeDefinition {
            id: ModeId(0), targets: vec![], target_groups: vec![], distinct_this_turn: false,
            instructions: vec![Operation::ChoosePublicObject {
                choice: PublicObjectChoice::ControlledCreatureIndestructible,
            }],
        },
        ModeDefinition {
            id: ModeId(1), targets: vec![], target_groups: vec![], distinct_this_turn: false,
            instructions: vec![Operation::DestructionBatch { batch: DestructionBatch {
                recipients: RecipientRef::Battlefield { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                }},
                regeneration: RegenerationPolicy::Allowed,
            }}],
        },
    ];
    let mut game = v6_game(vec![
        spell, card(ELVES, "Own creature", CardType::Creature, ManaColor::Green),
        card(ISAMARU, "Other creature", CardType::Creature, ManaColor::White),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(ISAMARU, B, Zone::Battlefield),
        fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(MOUNTAIN, A, Zone::Battlefield),
    ]);
    let own = stable_object(&game, ELVES);
    let foreign = stable_object(&game, ISAMARU);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }),
        vec![choice("mode", [0,1].into_iter().map(|mode| ChoiceValue::Option {
            id: format!("mode_{mode}"),
        }).collect())]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let denied = public_object_entry_reply(&game, foreign);
    let reply = public_object_entry_reply(&game, own);
    let before = snapshot(&game);
    assert!(game.submit(&denied).is_err());
    assert_eq!(snapshot(&game), before);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.object(own).unwrap().zone, Zone::Battlefield);
    assert_eq!(game.state.card(foreign.id).unwrap().zone, Zone::Graveyard);
}

#[test]
fn keep_by_type_reuses_multitype_permanent_and_restores_ordered_public_choices() {
    use crate::game::artifacts::private_selection::KeepPermanentTypes;
    use crate::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
    let mut spell = card(BOLT, "Keep by roles", CardType::Sorcery, ManaColor::Red);
    spell.abilities[0].instructions = vec![Operation::ChooseCardsApnap {
        selection: ApnapSelection {
            players: RecipientRef::AllPlayers,
            zone: ApnapZone::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            count: 1,
            count_expr: None,
            minimum: None,
            alternative_discard: None,
            hidden: false,
            action: ApnapAction::KeepByType {
                mode: KeepPermanentTypes::ArtifactCreatureEnchantmentLand,
                chooser: crate::game::artifacts::private_selection::KeepChoiceActor::AffectedPlayer,
            },
        },
    }];
    let mut both = card(
        ELVES,
        "Artifact creature",
        CardType::Creature,
        ManaColor::Green,
    );
    both.card_types.insert(0, CardType::Artifact);
    let mut game = v6_game(
        vec![
            spell,
            both,
            card(
                ISAMARU,
                "Other creature",
                CardType::Creature,
                ManaColor::White,
            ),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
        ],
    );
    let legal = |game: &Game, seat, definition| {
        game.state
            .cards()
            .find(|card| card.controller == seat && card.definition == definition)
            .unwrap()
            .reference()
    };
    let target = |slot, object| {
        choice(
            slot,
            vec![ChoiceValue::Target {
                target: Target::Object { object },
            }],
        )
    };
    let kept = legal(&game, A, ELVES);
    let sacrificed = stable_object(&game, ISAMARU);
    let land = stable_object(&game, MOUNTAIN);
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let bad = command(
        &game,
        A,
        |action| matches!(action, Action::Choose),
        vec![
            target("keep_artifact", sacrificed),
            target("keep_creature", kept),
            target("keep_land", land),
        ],
    );
    let before = snapshot(&game);
    assert!(game.submit(&bad).is_err());
    assert_eq!(snapshot(&game), before);
    let choose_a = command(
        &game,
        A,
        |action| matches!(action, Action::Choose),
        vec![
            target("keep_artifact", kept),
            target("keep_creature", kept),
            target("keep_land", land),
        ],
    );
    let events = game.submit(&choose_a).unwrap().events;
    assert_eq!(
        events
            .iter()
            .filter(|event| matches!(event.kind, EventKind::PermanentKeptByType { .. }))
            .count(),
        3
    );
    assert!(game.state.objects_in(A, Zone::Graveyard).is_empty());
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let opponent = legal(&game, B, ELVES);
    let choose_b = command(
        &game,
        B,
        |action| matches!(action, Action::Choose),
        vec![
            target("keep_artifact", opponent),
            target("keep_creature", opponent),
        ],
    );
    assert_eq!(
        game.submit(&choose_b).unwrap().events,
        restored.submit(&choose_b).unwrap().events
    );
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(
        game.state.card(sacrificed.id).unwrap().zone,
        Zone::Graveyard
    );
    assert_eq!(game.state.object(kept).unwrap().zone, Zone::Battlefield);
    assert_eq!(game.state.object(land).unwrap().zone, Zone::Battlefield);
}

#[test]
fn shared_entry_return_offers_another_controlled_permanent_with_matching_type() {
    use crate::game::artifacts::{
        ApnapAction, ApnapSelection, ApnapZone, ControllerRelation, RecipientRef, TriggerEvent,
        fixture_ability,
    };
    use crate::game::events::{
        Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
    };
    const WATCHER: &str = "8b4b1f66-1ec1-4aa2-b4de-5e5f11e8c7a6";
    let mut watcher = card(
        WATCHER,
        "Shared entry return",
        CardType::Artifact,
        ManaColor::Colorless,
    );
    watcher.abilities.push(fixture_ability(
        format!("{WATCHER}:return"),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_none: vec![CardType::Artifact],
                        ..Default::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                intervening: None,
                limit: None,
            }),
        },
        vec![],
        vec![Operation::ChooseCardsApnap {
            selection: ApnapSelection {
                players: RecipientRef::Controller,
                zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    ..Default::default()
                },
                count: 1,
                count_expr: None,
                minimum: Some(0),
                alternative_discard: None,
                hidden: false,
                action: ApnapAction::ReturnSharedEntryType,
            },
        }],
    ));
    let mut game = v6_game(
        vec![
            watcher,
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            card(ELVES, "Entrant", CardType::Creature, ManaColor::Green),
            card(
                ISAMARU,
                "Matching permanent",
                CardType::Creature,
                ManaColor::White,
            ),
        ],
        vec![
            fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Hand),
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
        ],
    );
    let own = game
        .state
        .cards()
        .find(|c| c.controller == A && c.definition == ISAMARU)
        .unwrap()
        .reference();
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    pass(&mut game, A);
    pass(&mut game, B);
    let granted = |game: &Game, object| {
        command(
            game,
            A,
            |action| matches!(action, Action::Choose),
            vec![choice(
                crate::game::scheduler::replies::SELECTION_CARDS,
                vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            )],
        )
    };
    let entrant = stable_object(&game, ELVES);
    let invalid = granted(&game, entrant);
    let before = snapshot(&game);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);
    let choose = granted(&game, own);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&choose).unwrap().events,
        restored.submit(&choose).unwrap().events
    );
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.card(own.id).unwrap().zone, Zone::Hand);
    assert_eq!(game.state.object(entrant).unwrap().zone, Zone::Battlefield);
}

#[test]
fn keep_by_type_chooser_uses_committed_black_and_red_payment() {
    use crate::game::artifacts::private_selection::{KeepChoiceActor, KeepPermanentTypes};
    use crate::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
    const SWAMP: &str = "5676079f-6009-4e77-8e31-4d3d2f6a5b70";
    for both in [false, true] {
        let mut spell = card(BOLT, "Paid color keep", CardType::Sorcery, ManaColor::Black);
        // Keep the same printed price and vary which color pays the generic pip.
        spell.mana_cost.as_mut().unwrap().generic = 1;
        let generic_land = if both {
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)
        } else {
            card(PLAINS, "Plains", CardType::Land, ManaColor::White)
        };
        let generic_land_fixture = fixture_card(&generic_land.id, A, Zone::Battlefield);
        spell.abilities[0].instructions = vec![Operation::ChooseCardsApnap {
            selection: ApnapSelection {
                players: RecipientRef::AllPlayers,
                zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                count: 1,
                count_expr: None,
                minimum: None,
                alternative_discard: None,
                hidden: false,
                action: ApnapAction::KeepByType {
                    mode: KeepPermanentTypes::FourNonlandTypes,
                    chooser: KeepChoiceActor::ControllerIfBlackAndRedSpent,
                },
            },
        }];
        let mut game = v6_game(
            vec![
                spell,
                card(SWAMP, "Swamp", CardType::Land, ManaColor::Black),
                generic_land,
                card(ELVES, "Held creature", CardType::Creature, ManaColor::Green),
            ],
            vec![
                fixture_card(BOLT, A, Zone::Hand),
                fixture_card(SWAMP, A, Zone::Battlefield),
                generic_land_fixture,
                fixture_card(ELVES, B, Zone::Battlefield),
            ],
        );
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![],
        );
        game.submit(&cast).unwrap();
        let paid = crate::game::scheduler::stack(&game.state)
            .last()
            .unwrap()
            .paid_cost
            .as_ref()
            .unwrap();
        assert_eq!(paid.mana_spent[ManaColor::Black.index()], 1);
        assert_eq!(paid.mana_spent[ManaColor::Red.index()], u32::from(both));
        assert_eq!(paid.mana_spent[ManaColor::White.index()], u32::from(!both));
        let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let seat = if both { A } else { B };
        let creature = stable_object(&game, ELVES);
        let choose = command(
            &game,
            seat,
            |action| matches!(action, Action::Choose),
            vec![choice(
                "keep_creature",
                vec![ChoiceValue::Target {
                    target: Target::Object { object: creature },
                }],
            )],
        );
        let events = game.submit(&choose).unwrap().events;
        assert!(events.iter().any(
            |event| matches!(event.kind, EventKind::PermanentKeptByType {
            seat: B, chooser, permanent, ..
        } if chooser == seat && permanent == creature)
        ));
        assert_eq!(game.state.object(creature).unwrap().zone, Zone::Battlefield);
    }
}
