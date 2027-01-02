#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::scheduler::Step;
use crate::game::artifacts::{Keyword, TriggerEvent, fixture_ability};
use crate::game::artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef, EffectiveStat};
use super::{
    A, AbilityKind, Action, ActivationResult, ActivationSpec, Arc, B, BOLT, CardType, ChoiceValue,
    CostSpec, ELVES, ErrorCode, FOREST, Game, ISAMARU, MOUNTAIN, ManaColor, ManaCost,
    ObjectPredicate, ObjectRef, Operation, Target, TargetRequirement, Zone, card, choice, command,
    current_characteristics, fixed_cost, fixture_card, pass, reject_unchanged, snapshot,
    stable_object, target, v6_game,
};

#[test]
fn colored_hand_entry_shrink_rejects_wrong_color_and_restores_private_choice() {
    use crate::game::artifacts::ColoredHandFollowup;
    use crate::game::events::EventKind;
    use crate::game::layers::current_characteristics;

    let mut source = card(ELVES, "Entry trigger", CardType::Creature, ManaColor::Black);
    source.mana_cost = Some(fixed_cost(0));
    source.abilities.push(fixture_ability(
        format!("{ELVES}:etb"),
        AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        vec![TargetRequirement::Creature],
        vec![Operation::RevealColoredHandThenEffect {
            color: Some(ManaColor::Black),
            followup: ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn {
                target: 0, power_coefficient: -1, toughness_coefficient: -1,
            },
        }],
    ));
    let mut black = card(BOLT, "Private black card", CardType::Instant, ManaColor::Black);
    black.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut game = v6_game(vec![
        source, black,
        card(FOREST, "Unrevealed land", CardType::Land, ManaColor::Green),
        card(ISAMARU, "Target creature", CardType::Creature, ManaColor::White),
    ], vec![
        fixture_card(ELVES, A, Zone::Hand), fixture_card(BOLT, A, Zone::Hand),
        fixture_card(FOREST, A, Zone::Hand), fixture_card(ISAMARU, B, Zone::Battlefield),
    ]);
    let source = stable_object(&game, ELVES);
    let black = stable_object(&game, BOLT);
    let hidden = stable_object(&game, FOREST);
    let victim = stable_object(&game, ISAMARU);
    let cast = command(&game, A,
        |action| matches!(action, Action::Cast { source: object, .. } if *object == source), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let aim = command(&game, A,
        |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        vec![target(Target::Object { object: victim })]);
    game.submit(&aim).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let reveal = |object| command(&game, A, |action| *action == Action::Choose,
        vec![choice("reveal_colored_hand", vec![ChoiceValue::Target {
            target: Target::Object { object },
        }])]);
    let invalid = reveal(hidden);
    let valid = reveal(black);
    let before = snapshot(&game);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let resolved = game.submit(&valid).unwrap();
    assert_eq!(resolved.events, restored.submit(&valid).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert!(resolved.events.iter().any(|event| matches!(&event.kind,
        EventKind::HandRevealed { owner: A, contents } if
            matches!(contents.as_slice(), [face] if face.object == black))));
    let facts = current_characteristics(&game.state, &game.catalog, victim).unwrap().unwrap();
    assert_eq!((facts.power, facts.toughness), (Some(1), Some(1)));
    for object in [black, hidden] {
        assert_eq!(game.state.object(object).unwrap().zone, Zone::Hand);
    }
}

#[test]
fn mill_then_land_shrink_counts_the_current_own_graveyard_after_restore() {
    use crate::game::artifacts::{LibraryInstruction, MillPlayer};
    use crate::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction, ZoneScope};

    let mut spell = card(BOLT, "Mill then shrink", CardType::Sorcery, ManaColor::Red);
    spell.abilities[0].targets = vec![TargetRequirement::Creature];
    let shrink = AmountExpr::Adjusted {
        expr: Box::new(AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Graveyard { scope: ZoneScope::Controller },
                predicate: ObjectPredicate { zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Land], ..Default::default() },
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }),
        arithmetic: AmountArithmetic { multiplier: -1, ..Default::default() },
    };
    spell.abilities[0].instructions = vec![
        Operation::Library { instruction: LibraryInstruction::Mill { count: 4, player: MillPlayer::Controller } },
        Operation::ModifyTargetDynamic {
            target: 0, power: shrink.clone(), toughness: shrink, keywords: vec![], up_to: None, condition: None,
        },
    ];
    let mut creature = card(ELVES, "Shrinking creature", CardType::Creature, ManaColor::Green);
    creature.power = Some(5);
    creature.toughness = Some(5);
    let mut game = v6_game(vec![spell, creature,
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand),
        fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(MOUNTAIN, A, Zone::Library),
        fixture_card(MOUNTAIN, A, Zone::Graveyard),
        fixture_card(MOUNTAIN, B, Zone::Graveyard),
        fixture_card(ELVES, B, Zone::Battlefield),
        fixture_card(ELVES, A, Zone::Library),
    ]);
    let subject = game.state.battlefield().find(|card| card.definition == ELVES).unwrap().reference();
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let wrong = command(&game, A, cast, vec![target(Target::Player { seat: B })]);
    reject_unchanged(&mut game, &wrong, ErrorCode::InvalidSelection);
    let declare = command(&game, A, cast, vec![target(Target::Object { object: subject })]);
    game.submit(&declare).unwrap();
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
    }
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert!(replay.state.objects_in(A, Zone::Library).is_empty());
    let facts = current_characteristics(&replay.state, &replay.catalog, subject).unwrap().unwrap();
    assert_eq!((facts.power, facts.toughness), (Some(3), Some(3)));
}

#[test]
fn optional_combat_hit_land_setting_has_exact_trigger_and_source_expiration() {
    use crate::game::artifacts::entry::BasicLandType;
    use crate::game::artifacts::recipient::{OptionalControlled, RecipientRef};
    use crate::game::combat::declaration_slot_id;
    use crate::game::events::{Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing};
    use crate::game::layers::Duration;
    use super::decision;

    let mut source = card(ELVES, "Combat land setting", CardType::Creature, ManaColor::White);
    source.keywords.push(Keyword::Haste);
    let land_target = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Land], ..Default::default()
    }};
    source.abilities.push(fixture_ability(format!("{ELVES}:hit"), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
            timing: Timing::SelfCombatDamage {
                recipient: SelfCombatDamageRecipient::Player, opponents_only: false,
            }, limit: None, intervening: None,
        }),
    }, vec![land_target], vec![Operation::OptionalControlled { optional: OptionalControlled {
        actor: RecipientRef::Controller,
        body: vec![Operation::SetTargetBasicLandType {
            target:0,basic:BasicLandType::Plains,duration:Duration::UntilSourceBattlefieldExit,
        }],
    }}]));
    let mut wrong = source.clone();
    wrong.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong]).is_err());
    let mut removal = card(BOLT,"Remove combat source",CardType::Instant,ManaColor::Red);
    removal.mana_cost = Some(fixed_cost(0));
    removal.abilities[0].targets = vec![TargetRequirement::Creature];
    removal.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
    let mut game = v6_game(vec![source,removal,
        card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red),
        card(ISAMARU,"Possible blocker",CardType::Creature,ManaColor::White),
    ],vec![
        fixture_card(ELVES,A,Zone::Battlefield),fixture_card(BOLT,B,Zone::Hand),
        fixture_card(MOUNTAIN,B,Zone::Battlefield),fixture_card(ISAMARU,B,Zone::Battlefield),
    ]);
    let source = stable_object(&game,ELVES);
    let land = stable_object(&game,MOUNTAIN);
    let advance = |game: &mut Game, needs_targets: bool| {
        for _ in 0..32 {
            let actor=game.decision_owner().unwrap();
            let view=decision(game,actor);
            if view.offers.iter().any(|offer| if needs_targets {
                matches!(offer.action,Action::ChooseTriggerTargets { .. })
            } else { offer.action==Action::DeclareAttackers }) {
                return;
            }
            if view.offers.iter().any(|offer| offer.action==Action::DeclareBlockers) {
                let no_blocks=command(game,actor,|action|*action==Action::DeclareBlockers,vec![]);
                game.submit(&no_blocks).unwrap();
            } else {
                pass(game,actor);
            }
        }
        panic!("expected combat or combat trigger target declaration");
    };
    advance(&mut game,false);
    let attack=command(&game,A,|action|*action==Action::DeclareAttackers,vec![
        choice(&declaration_slot_id(source),vec![ChoiceValue::Target {target:Target::Player {seat:B}}])]);
    game.submit(&attack).unwrap();
    advance(&mut game,true);
    let pick=|game:&Game, object|command(game,A,|action|matches!(action,Action::ChooseTriggerTargets { .. }),
        vec![target(Target::Object {object})]);
    let invalid=pick(&game,source);
    reject_unchanged(&mut game,&invalid,ErrorCode::InvalidSelection);
    game.submit(&pick(&game,land)).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let mut replay=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    let reply=|game:&Game,id:&str|command(game,A,|action|*action==Action::Choose,
        vec![choice("optional_effect",vec![ChoiceValue::Option {id:id.into()}])]);
    let subtypes=|game:&Game|current_characteristics(&game.state,&game.catalog,land).unwrap().unwrap().subtypes;
    let decline=reply(&replay,"decline");
    replay.submit(&decline).unwrap();
    assert_eq!(subtypes(&replay),["Mountain"]);
    game.submit(&reply(&game,"apply")).unwrap();
    assert_eq!(subtypes(&game),["plains"]);
    pass(&mut game,A);
    let remove=command(&game,B,|action|matches!(action,Action::Cast { .. }),vec![target(Target::Object {object:source})]);
    game.submit(&remove).unwrap();
    pass(&mut game,B);
    pass(&mut game,A);
    assert_eq!(subtypes(&game),["Mountain"]);
    Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
}

#[test]
fn kicked_land_setting_commits_and_expires_with_the_exact_source() {
    use crate::game::artifacts::entry::BasicLandType;
    use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};
    use crate::game::layers::Duration;

    let operation = Operation::SetTargetBasicLandType {
        target: 0, basic: BasicLandType::Island, duration: Duration::UntilSourceLeaves,
    };
    let mut source = card(ELVES, "Land-setting creature", CardType::Creature, ManaColor::Green);
    source.abilities[0].costs = Some(CostSpec { kicker: Some(fixed_cost(1)), ..Default::default() });
    let land = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Land], ..Default::default()
    }};
    source.abilities.push(fixture_ability(format!("{ELVES}:entry"), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            timing: Timing::KickedEntry, source: SourceRoster::Battlefield,
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }),
    }, vec![land], vec![operation]));
    let mut wrong = source.clone();
    let Operation::SetTargetBasicLandType { basic, .. } = &mut wrong.abilities[1].instructions[0]
    else { panic!("expected land setting"); };
    *basic = BasicLandType::Plains;
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong]).is_err());
    let mut answer = card(BOLT, "Removal response", CardType::Instant, ManaColor::Red);
    answer.mana_cost = Some(fixed_cost(0));
    answer.abilities[0].targets = vec![TargetRequirement::Creature];
    answer.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];

    let mut game = v6_game(vec![source, answer,
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    ], vec![
        fixture_card(ELVES, A, Zone::Hand),
        fixture_card(FOREST, A, Zone::Battlefield),
        fixture_card(FOREST, A, Zone::Battlefield),
        fixture_card(MOUNTAIN, B, Zone::Battlefield),
        fixture_card(BOLT, B, Zone::Hand),
    ]);
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let land = stable_object(&game, MOUNTAIN);
    let subtype = |game: &Game| {
        current_characteristics(&game.state, &game.catalog, land).unwrap().unwrap().subtypes
    };
    let printed_subtypes = subtype(&game);
    assert_eq!(printed_subtypes, ["Mountain"]);
    let declare = command(&game, A, cast,
        vec![choice("kicker", vec![ChoiceValue::Option { id: "pay".into() }])]);
    game.submit(&declare).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let source = stable_object(&game, ELVES);
    let wrong = command(&game, A, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        vec![target(Target::Object { object: source })]);
    reject_unchanged(&mut game, &wrong, ErrorCode::InvalidSelection);
    let choose = command(&game, A, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        vec![target(Target::Object { object: land })]);
    game.submit(&choose).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(subtype(&replay), ["island"]);
    pass(&mut replay, A);
    let remove = command(&replay, B, cast, vec![target(Target::Object { object: source })]);
    replay.submit(&remove).unwrap();
    pass(&mut replay, B);
    pass(&mut replay, A);
    assert_eq!(replay.state.card(source.id).unwrap().zone, Zone::Graveyard);
    assert_eq!(subtype(&replay), printed_subtypes);
    Game::restore(Arc::clone(&replay.catalog), replay.snapshot()).unwrap();
}

#[test]
fn activated_base_x_and_creature_types_use_the_same_paid_cohort_after_restore() {
    use crate::game::artifacts::ActivationSpec;
    let mut source = card(ELVES, "Base and subtypes source", CardType::Creature, ManaColor::Green);
    let mut activation = ActivationSpec::from_v1(ManaColor::Green);
    activation.cost.mana = fixed_cost(0);
    activation.cost.tap_source = false;
    activation.result = ActivationResult::Stack;
    source.abilities.push(fixture_ability(format!("{ELVES}:base-and-types"),
        AbilityKind::Activated { activation },
        vec![], vec![Operation::SetControlledCreatureBaseToX {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX), all_creature_types: true,
        }]));
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![source.clone()]).is_err());
    source.abilities.last_mut().unwrap().costs = Some(CostSpec { x_units: 1, ..Default::default() });
    let mut game = v6_game(vec![
        source, card(ISAMARU, "Other creature", CardType::Creature, ManaColor::White),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ], vec![
        fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(ISAMARU, A, Zone::Battlefield),
        fixture_card(ISAMARU, B, Zone::Battlefield),
        fixture_card(FOREST, A, Zone::Battlefield),
        fixture_card(FOREST, A, Zone::Battlefield),
        fixture_card(FOREST, A, Zone::Battlefield),
    ]);
    let activate = |action: &Action| matches!(action, Action::Activate { .. });
    let declare = |game: &Game, value| command(game, A, activate, vec![
        choice("x", vec![ChoiceValue::Number { value }]),
    ]);
    let refused = declare(&game, 4);
    reject_unchanged(&mut game, &refused, ErrorCode::InvalidSelection);
    let paid = declare(&game, 3);
    game.submit(&paid).unwrap();
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
    }
    assert_eq!(snapshot(&game), snapshot(&replay));
    for creature in replay.state.battlefield().filter(|card| card.definition != FOREST) {
        let facts = current_characteristics(&replay.state, &replay.catalog, creature.reference()).unwrap().unwrap();
        assert_eq!((facts.power, facts.toughness, facts.all_creature_types),
            if creature.controller == A { (Some(3), Some(3), true) } else { (Some(2), Some(2), false) });
    }
}

#[test]
fn source_land_animation_uses_paid_x_or_owned_commander_value_after_restore() {
    use crate::game::artifacts::instruction::LandAnimationBase;

    for (base, expected, subtype) in [
        (LandAnimationBase::PaidX, 2, "hydra"),
        (
            LandAnimationBase::GreatestOwnedCommanderManaValue,
            4,
            "plant",
        ),
    ] {
        let mut land = card(BOLT, "Living land", CardType::Land, ManaColor::Green);
        land.basic = false;
        land.subtypes.clear();
        let mut activation = ActivationSpec::from_v1(ManaColor::Green);
        activation.cost.tap_source = false;
        activation.cost.mana = ManaCost {
            generic: 0,
            colored: [0, 0, 0, 0, 1, 0],
        };
        activation.result = ActivationResult::Stack;
        let mut animate = fixture_ability(
            format!("{BOLT}:animate"),
            AbilityKind::Activated { activation },
            vec![],
            vec![Operation::AnimateSourceLand {
                base,
                color: ManaColor::Green,
                subtype: subtype.into(),
                keywords: if base == LandAnimationBase::PaidX {
                    vec![]
                } else {
                    vec![Keyword::Reach]
                },
            }],
        );
        if base == LandAnimationBase::PaidX {
            land.abilities.push(animate.clone());
            assert!(crate::game::artifacts::fixture_catalog_v6(vec![land.clone()]).is_err());
            land.abilities.pop();
            animate.costs = Some(CostSpec {
                x_units: 1,
                x_min: 1,
                ..Default::default()
            });
        }
        land.abilities.push(animate);
        let mut commander = card(
            ELVES,
            "Owned commander",
            CardType::Creature,
            ManaColor::Green,
        );
        commander.legendary = true;
        commander.mana_cost = Some(fixed_cost(4));
        let mut opposing = card(
            ISAMARU,
            "Other commander",
            CardType::Creature,
            ManaColor::Green,
        );
        opposing.legendary = true;
        opposing.mana_cost = Some(fixed_cost(6));
        let mut owned_row = fixture_card(ELVES, A, Zone::Command);
        owned_row.commander = true;
        let mut opposing_row = fixture_card(ISAMARU, B, Zone::Command);
        opposing_row.commander = true;
        let mut game = v6_game(
            vec![
                land,
                commander,
                opposing,
                card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            ],
            vec![
                fixture_card(BOLT, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                owned_row,
                opposing_row,
            ],
        );
        let source = stable_object(&game, BOLT);
        let action = |action: &Action| {
            matches!(action, Action::Activate { source: object, ability, .. }
            if *object == source && ability.ends_with(":animate"))
        };
        let declare = |value| vec![choice("x", vec![ChoiceValue::Number { value }])];
        let selections = if base == LandAnimationBase::PaidX {
            let refused = command(&game, A, action, declare(0));
            reject_unchanged(&mut game, &refused, ErrorCode::InvalidSelection);
            declare(2)
        } else {
            vec![]
        };
        let activation = command(&game, A, action, selections);
        game.submit(&activation).unwrap();
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
        }
        let facts = current_characteristics(&replay.state, &replay.catalog, source)
            .unwrap()
            .unwrap();
        assert_eq!(
            (facts.power, facts.toughness),
            (Some(expected), Some(expected))
        );
        assert!(facts.has_type(CardType::Land) && facts.has_type(CardType::Creature));
        assert_eq!(facts.colors, [ManaColor::Green]);
        assert!(facts.subtypes.iter().any(|kind| kind == subtype));
        assert_eq!(
            facts.has_keyword(Keyword::Reach),
            base == LandAnimationBase::GreatestOwnedCommanderManaValue
        );
        Game::restore(Arc::clone(&replay.catalog), replay.snapshot()).unwrap();
    }
}

#[test]
fn announced_switch_stats_uses_only_chosen_creatures_after_restore() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};

    let mut source = card(ELVES, "Switch source", CardType::Creature, ManaColor::Green);
    source.power = Some(1);
    source.toughness = Some(5);
    let mut recipient = card(
        ISAMARU,
        "Chosen creature",
        CardType::Creature,
        ManaColor::White,
    );
    recipient.power = Some(3);
    recipient.toughness = Some(6);
    let mut trigger = fixture_ability(
        format!("{ELVES}:switch"),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::BeginningCombat,
                    player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::SwitchAnnouncedCreatureStats],
    );
    trigger.target_groups = vec![TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::Creature,
        TargetCount::AnyNumber { minimum: 0 },
    )];
    source.abilities.push(trigger);
    let mut game = v6_game(
        vec![
            source,
            recipient,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ],
    );
    pass(&mut game, A);
    pass(&mut game, B);
    let source = stable_object(&game, ELVES);
    let chosen = stable_object(&game, ISAMARU);
    let land = stable_object(&game, MOUNTAIN);
    let select = |objects: &[ObjectRef]| {
        choice(
            "target_group_0",
            objects
                .iter()
                .map(|&object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        )
    };
    let picks = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
    let declined = command(&game, A, picks, vec![select(&[land])]);
    reject_unchanged(&mut game, &declined, ErrorCode::InvalidSelection);
    let accepted = command(&game, A, picks, vec![select(&[chosen])]);
    game.submit(&accepted).unwrap();
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
    }
    for (object, expected) in [(source, (1, 5)), (chosen, (6, 3))] {
        let current = current_characteristics(&replay.state, &replay.catalog, object)
            .unwrap()
            .unwrap();
        assert_eq!(
            (current.power, current.toughness),
            (Some(expected.0), Some(expected.1))
        );
    }
    let snapshot = replay.snapshot();
    Game::restore(Arc::clone(&replay.catalog), snapshot.clone()).unwrap();
    let mut forged = serde_json::to_value(snapshot).unwrap();
    let switch = forged["state"]["continuous_effects"].as_array_mut().unwrap()
        .iter_mut().find(|effect| effect["switch_pt"] == true).unwrap();
    switch["modifier"]["power"] = serde_json::json!(1);
    assert!(Game::restore(Arc::clone(&replay.catalog), serde_json::from_value(forged).unwrap()).is_err());
}

#[test]
fn announced_land_animation_uses_departed_source_power_after_restore() {
    use crate::game::artifacts::ControllerRelation;
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::quantity::ObjectRead;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};

    let mut source = card(
        ELVES,
        "Animation source",
        CardType::Creature,
        ManaColor::Green,
    );
    source.power = Some(4);
    let mut trigger = fixture_ability(
        format!("{ELVES}:animate"),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::BeginningCombat,
                    player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::AnimateAnnouncedLand {
            base: AmountExpr::SourceStat {
                characteristic: EffectiveStat::Power,
                read: ObjectRead::CurrentOrDeparture,
            },
            subtype: "elemental".into(),
            keywords: vec![Keyword::Trample, Keyword::Haste],
        }],
    );
    trigger.target_groups = vec![TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Land],
                ..Default::default()
            },
        },
        TargetCount::up_to(1),
    )];
    source.abilities.push(trigger);

    let mut removal = card(BOLT, "Destroy creature", CardType::Instant, ManaColor::Red);
    removal.abilities[0].targets = vec![TargetRequirement::Creature];
    removal.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
    let mut game = v6_game(
        vec![
            source,
            removal,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ],
        vec![
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, B, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Hand),
        ],
    );
    pass(&mut game, A);
    pass(&mut game, B);
    let source = stable_object(&game, ELVES);
    let land = stable_object(&game, FOREST);
    let opponent_land = stable_object(&game, MOUNTAIN);
    let choice_for = |object| {
        vec![choice(
            "target_group_0",
            vec![ChoiceValue::Target {
                target: Target::Object { object },
            }],
        )]
    };
    let targets = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
    let wrong = command(&game, A, targets, choice_for(opponent_land));
    reject_unchanged(&mut game, &wrong, ErrorCode::InvalidSelection);
    let valid = command(&game, A, targets, choice_for(land));
    game.submit(&valid).unwrap();
    pass(&mut game, A);
    let destroy_source = command(
        &game,
        B,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: source })],
    );
    game.submit(&destroy_source).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    assert!(game.state.object(source).is_err());
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
    }
    let facts = current_characteristics(&replay.state, &replay.catalog, land)
        .unwrap()
        .unwrap();
    assert!(facts.has_type(CardType::Land) && facts.has_type(CardType::Creature));
    assert_eq!((facts.power, facts.toughness), (Some(4), Some(4)));
    assert!(facts.has_keyword(Keyword::Haste) && facts.has_keyword(Keyword::Trample));
    Game::restore(Arc::clone(&replay.catalog), replay.snapshot()).unwrap();
}
