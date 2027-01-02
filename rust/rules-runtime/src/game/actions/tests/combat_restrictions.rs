#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::combat::declaration_slot_id;
use crate::game::artifacts::{ControllerRelation, Keyword};
use super::{
    A, AbilityKind, Action, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
    Arc, B, BOLT, CardType, ChoiceValue, ELVES, ErrorCode, FOREST, Game, ISAMARU, MOUNTAIN,
    ManaColor, ObjectPredicate, ObjectRef, Operation, PLAINS, Target, TargetRequirement, Zone,
    card, choice, command, current_characteristics, decision, fixed_cost, fixture_card, pass,
    reject_unchanged, snapshot, stable_object, target, v6_game,
};
use super::activated_effects::activation_regression_fixture;

#[test]
fn paid_equipment_grants_artifact_landwalk_against_the_actual_defender_after_restore() {
    use crate::game::artifacts::continuous::RecipientBinding;
    use crate::game::artifacts::{ContinuousModifier, ControllerRelation, Keyword, fixture_ability};
    use crate::game::combat::declaration_slot_id;
    use crate::game::layers::Modifier;

    const GEAR: &str = "b79cccea-e886-441c-87c2-34bb1d51eea0";
    const DEFENDER_LAND: &str = "c9a6bfec-a260-4fd2-b2e0-20bd5f257623";
    const SEPARATE_ARTIFACT: &str = "a1c90642-6ded-4ae0-83d3-592ef49690db";
    let mut gear = card(GEAR, "Walking gear", CardType::Artifact, ManaColor::Colorless);
    gear.mana_cost = Some(fixed_cost(1));
    gear.subtypes = vec!["equipment".into()];
    let creature = ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
    };
    gear.abilities.push(fixture_ability(
        format!("{GEAR}:bonus"),
        AbilityKind::Continuous { modifier: ContinuousModifier {
            recipients: RecipientBinding::AttachedObject { predicate: creature.clone() },
            modifier: Modifier { power: 2, keywords: vec![Keyword::ArtifactLandwalk], ..Default::default() },
        }},
        vec![], vec![],
    ));
    gear.abilities.push(fixture_ability(
        format!("{GEAR}:equip"),
        AbilityKind::Activated { activation: ActivationSpec {
            access: crate::game::artifacts::ActivationAccess::BattlefieldController,
            spend_restriction: None,
            requirements: Default::default(),
            timing: ActivationTiming::Sorcery,
            cost: ActivationCost { mana:fixed_cost(1), tap_source:false, ..ActivationSpec::from_v1(ManaColor::Colorless).cost },
            result: ActivationResult::Stack,
        }},
        vec![TargetRequirement::Object { predicate: ObjectPredicate {
            controller: ControllerRelation::ContextController, ..creature
        }}],
        vec![Operation::AttachSource { target:0 }],
    ));
    for dual_type_land in [false, true] {
        let mut land = card(DEFENDER_LAND, "Defender's land", CardType::Land, ManaColor::Colorless);
        land.basic = false;
        land.subtypes.clear();
        if dual_type_land { land.card_types.insert(0, CardType::Artifact); }
        let mut game = v6_game(
            vec![gear.clone(), land,
                card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red),
                card(ELVES,"Attacker",CardType::Creature,ManaColor::Green),
                card(ISAMARU,"Blocker",CardType::Creature,ManaColor::White),
                card(SEPARATE_ARTIFACT,"Separate artifact",CardType::Artifact,ManaColor::Colorless)],
            vec![fixture_card(GEAR,A,Zone::Battlefield), fixture_card(MOUNTAIN,A,Zone::Battlefield),
                fixture_card(ELVES,A,Zone::Battlefield), fixture_card(ISAMARU,B,Zone::Battlefield),
                fixture_card(DEFENDER_LAND,B,Zone::Battlefield),
                fixture_card(SEPARATE_ARTIFACT,B,Zone::Battlefield)],
        );
        let source = stable_object(&game, GEAR);
        let attacker = stable_object(&game, ELVES);
        let blocker = stable_object(&game, ISAMARU);
        let equip = command(&game,A,|action| matches!(action,Action::Activate { source: actual, .. } if *actual == source),
            vec![target(Target::Object { object:attacker })]);
        game.submit(&equip).unwrap();
        pass(&mut game,A);
        pass(&mut game,B);
        let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let facts = crate::game::layers::current_characteristics(&game.state, &game.catalog, attacker)
            .unwrap().unwrap();
        assert!(facts.has_keyword(Keyword::ArtifactLandwalk));
        assert_eq!(facts.power, Some(4));
        let advance_to = |game: &mut Game, wanted: Action| {
            for _ in 0..32 {
                let actor = game.decision_owner().unwrap();
                if decision(game,actor).offers.iter().any(|offer| offer.action == wanted) { return; }
                pass(game,actor);
            }
            panic!("combat declaration did not arrive");
        };
        advance_to(&mut game, Action::DeclareAttackers);
        game.submit(&command(&game,A,|action| *action == Action::DeclareAttackers,
            vec![choice(&declaration_slot_id(attacker),
                vec![ChoiceValue::Target { target:Target::Player { seat:B } }])])).unwrap();
        let offers = crate::game::combat::blocker_offers(&game.catalog, &game.state, B).unwrap();
        assert_eq!(offers.iter().any(|offer| offer.blocker == blocker && offer.attackers.contains(&attacker)),
            !dual_type_land);
        if !dual_type_land {
            advance_to(&mut game, Action::DeclareBlockers);
            let block = command(&game,B,|action| *action == Action::DeclareBlockers,
                vec![choice(&declaration_slot_id(blocker),
                    vec![ChoiceValue::Target { target:Target::Object { object:attacker } }])]);
            game.submit(&block).unwrap();
        }
    }
}

#[test]
fn optional_attack_power_targets_current_cohort_and_preserves_the_source_after_restore() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    use crate::game::artifacts::recipient::OptionalControlled;
    use crate::game::artifacts::object_predicate::CombatStateFilter;
    use crate::game::artifacts::quantity::{AmountExpr, EffectiveStat, ObjectRead};
    use crate::game::combat::declaration_slot_id;

    let mut source = card(ELVES, "Cohort attacker", CardType::Creature, ManaColor::Green);
    source.power = Some(3);
    source.keywords.push(crate::game::artifacts::Keyword::Haste);
    source.abilities.push(fixture_ability(format!("{ELVES}:attack"),
        AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }, vec![],
        vec![Operation::OptionalControlled { optional: OptionalControlled {
            actor: crate::game::artifacts::RecipientRef::Controller,
            body: vec![Operation::ModifySelectionDynamic {
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    combat_state: Some(CombatStateFilter::Attacking), exclude_source: true, ..Default::default() },
                amount: AmountExpr::SourceStat { characteristic: EffectiveStat::Power, read: ObjectRead::CurrentOrDeparture },
                keywords: vec![],
            }],
        }}]));
    let mut wrong_occurrence = source.clone();
    wrong_occurrence.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong_occurrence]).is_err());
    let mut wrong_cohort = source.clone();
    let Operation::OptionalControlled { optional } = &mut wrong_cohort.abilities[1].instructions[0]
        else { panic!("expected the attack optional"); };
    let Operation::ModifySelectionDynamic { predicate, .. } = &mut optional.body[0]
        else { panic!("expected the attack modifier"); };
    predicate.exclude_source = false;
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong_cohort]).is_err());
    let mut ally = card(ISAMARU, "Ally", CardType::Creature, ManaColor::White);
    ally.keywords.push(crate::game::artifacts::Keyword::Haste);
    let mut game = v6_game(vec![source, ally], vec![
        fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(ISAMARU, A, Zone::Battlefield),
        fixture_card(ISAMARU, B, Zone::Battlefield),
    ]);
    for _ in 0..12 {
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
            break;
        }
        pass(&mut game, actor);
    }
    let own: Vec<_> = game.state.battlefield().filter(|card| card.controller == A)
        .map(|card| card.reference()).collect();
    let attack = command(&game, A, |action| *action == Action::DeclareAttackers,
        own.iter().map(|&object| choice(&declaration_slot_id(object),
            vec![ChoiceValue::Target { target: Target::Player { seat: B } }])).collect());
    game.submit(&attack).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    for (answer, ally_power) in [("decline", 2), ("apply", 5)] {
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let reply = command(&restored, A, |action| *action == Action::Choose, vec![
            choice("optional_effect", vec![ChoiceValue::Option { id: answer.into() }]),
        ]);
        restored.submit(&reply).unwrap();
        for permanent in restored.state.battlefield() {
            let expected = if permanent.definition == ELVES { 3 }
                else if permanent.controller == A { ally_power } else { 2 };
            let facts = crate::game::layers::current_characteristics(
                &restored.state, &restored.catalog, permanent.reference()).unwrap().unwrap();
            assert_eq!(facts.power, Some(expected));
        }
    }
}

#[test]
fn activated_blocker_filter_rechecks_both_power_and_subtype_through_combat_restore() {
    use crate::game::artifacts::{ActivationAccess, PowerBound};
    use crate::game::combat::declaration_rules::DeclarationRestriction;
    const LARGE: &str = "40000000-0000-4000-8000-000000000241";
    const WALL: &str = "40000000-0000-4000-8000-000000000242";
    const SMALL: &str = "40000000-0000-4000-8000-000000000243";
    let creature = ObjectPredicate { zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature], ..ObjectPredicate::default() };
    let operation = Operation::GrantDeclarationRestriction {
        target: 0, restriction: DeclarationRestriction::CantBeBlockedBy { predicate: ObjectPredicate {
            any_of: vec![
                ObjectPredicate { power: Some(PowerBound::AtMost(2)), ..creature.clone() },
                ObjectPredicate { subtypes_any: vec!["wall".into()], ..creature.clone() },
            ], ..creature
        }},
    };
    let source = activation_regression_fixture(ISAMARU, CardType::Creature,
        ActivationAccess::BattlefieldController, true, 0, vec![TargetRequirement::Creature], operation);
    let mut large = card(LARGE, "Large blocker", CardType::Creature, ManaColor::Green);
    large.power = Some(3);
    let mut wall = card(WALL, "Wall blocker", CardType::Creature, ManaColor::Green);
    wall.power = Some(3);
    wall.subtypes = vec!["wall".into()];
    let mut game = v6_game(vec![source, large, wall,
        card(SMALL, "Small blocker", CardType::Creature, ManaColor::Green),
        card(ELVES, "Attacking fixture", CardType::Creature, ManaColor::Green)],
        vec![fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(LARGE, B, Zone::Battlefield), fixture_card(WALL, B, Zone::Battlefield),
            fixture_card(SMALL, B, Zone::Battlefield)]);
    let source = stable_object(&game, ISAMARU);
    let attacker = stable_object(&game, ELVES);
    let activates = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
    let order = command(&game, A, activates, vec![target(Target::Object { object: attacker })]);
    game.submit(&order).unwrap();
    for actor in [A, B] { pass(&mut game, actor); }
    for _ in 0..24 {
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
            break;
        }
        pass(&mut game, actor);
    }
    let attack = command(&game, A, |action| *action == Action::DeclareAttackers,
        vec![choice(&declaration_slot_id(attacker), vec![ChoiceValue::Target { target: Target::Player { seat: B } }])]);
    game.submit(&attack).unwrap();
    for _ in 0..12 {
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareBlockers) {
            break;
        }
        pass(&mut game, actor);
    }
    let block = |game: &Game, blocker| command(game, B, |action| *action == Action::DeclareBlockers,
        vec![choice(&declaration_slot_id(blocker), vec![ChoiceValue::Target { target: Target::Object { object: attacker } }])]);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let before = game.snapshot();
    for invalid in [stable_object(&game, SMALL), stable_object(&game, WALL)] {
        let wrong = block(&game, invalid);
        assert!(game.submit(&wrong).is_err());
        assert_eq!(game.snapshot(), before);
    }
    let permitted = block(&game, stable_object(&game, LARGE));
    assert_eq!(game.submit(&permitted).unwrap().events, restored.submit(&permitted).unwrap().events);
    assert_eq!(game.snapshot(), restored.snapshot());
}

#[test]
fn grouped_block_restrictions_apply_to_only_the_declared_creature_roles_after_restore() {
    use crate::game::artifacts::{TargetGroup, action_targets::TargetGroupId, instruction::CreatureClauseAction};
    use crate::game::artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
    use crate::game::combat::declaration_rules::DeclarationRestriction;
    for land_first in [false,true] {
        let mut spell = card(BOLT,"Grouped restriction",CardType::Sorcery,ManaColor::Red);
        spell.abilities[0].target_groups = if land_first {
            TargetGroup::land_then_optional_creatures().into()
        } else { vec![TargetGroup::optional_creature_pair(TargetGroupId(0))] };
        spell.abilities[0].instructions = if land_first {
            vec![Operation::DestructionBatch { batch: DestructionBatch {
                recipients: RecipientRef::AnnouncedTarget { slot:0 }, regeneration: RegenerationPolicy::Allowed,
            }}, Operation::ApplyCreatureClause { group:1, action:CreatureClauseAction::CantBlockUntilEndOfTurn }]
        } else {
            vec![Operation::ApplyCreatureClause { group:0,action:CreatureClauseAction::ModifyFixedStats {power:1,toughness:0} },
                Operation::ApplyCreatureClause { group:0, action:CreatureClauseAction::CantBeBlockedUntilEndOfTurn }]
        };
        let mut game = v6_game(vec![
            spell, card(ELVES,"First",CardType::Creature,ManaColor::Green),
            card(ISAMARU,"Second",CardType::Creature,ManaColor::White),
            card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red),
            card(FOREST,"Forest",CardType::Land,ManaColor::Green),
        ], vec![
            fixture_card(BOLT,A,Zone::Hand), fixture_card(MOUNTAIN,A,Zone::Battlefield),
            fixture_card(FOREST,B,Zone::Battlefield), fixture_card(ELVES,B,Zone::Battlefield),
            fixture_card(ISAMARU,B,Zone::Battlefield),
        ]);
        let land = stable_object(&game, FOREST);
        let first = stable_object(&game, ELVES);
        let second = stable_object(&game, ISAMARU);
        let declare = |game: &Game, members: &[ObjectRef]| {
            let value = |object| ChoiceValue::Target { target: Target::Object { object } };
            let mut choices = Vec::new();
            if land_first {
                choices.push(choice("target_group_0",vec![value(land)]));
            }
            choices.push(choice(if land_first {"target_group_1"} else {"target_group_0"},
                members.iter().copied().map(value).collect()));
            command(game,A,|action| matches!(action,Action::Cast { .. }),choices)
        };
        let bad = declare(&game, &[land]);
        reject_unchanged(&mut game,&bad,ErrorCode::InvalidSelection);
        let cast = declare(&game,&[first,second]);
        game.submit(&cast).unwrap();
        let mut replay = Game::restore(game.catalog.clone(),game.snapshot()).unwrap();
        for seat in [A,B] {
            assert_eq!(pass(&mut game,seat).events,pass(&mut replay,seat).events);
        }
        assert_eq!(snapshot(&game),snapshot(&replay));
        for object in [first,second] {
            let facts = current_characteristics(&game.state,&game.catalog,object).unwrap().unwrap();
            let restriction = if land_first {DeclarationRestriction::CantBlock} else {DeclarationRestriction::CantBeBlocked};
            assert!(facts.declaration_rules.contains(&restriction));
            assert_eq!(facts.power,Some(if land_first {2} else {3}));
        }
        assert_eq!(game.state.card(land.id).unwrap().zone,if land_first {Zone::Graveyard} else {Zone::Battlefield});
    }
}

#[test]
fn solved_case_combat_grant_keeps_its_controller_target_after_source_leaves() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability, trigger::PlayerRelation};
    use crate::game::events::{
        Cardinality, CaseSolveCondition, InterveningCondition, SourceRoster, StepPlayer,
        Subscription, Timing,
    };
    use crate::game::scheduler::{Step, turn};
    use crate::game::layers::Modifier;

    const CASE: &str = "a41ca5e6-3240-4c44-81bc-58e50dd51122";
    let mut enchantment = card(CASE, "Case fixture", CardType::Enchantment, ManaColor::White);
    enchantment.subtypes = vec!["case".into()];
    let trigger = |step, guard| AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step {
                step, player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: Some(guard),
        }),
    };
    enchantment.abilities.push(fixture_ability(
        format!("{CASE}:solve"),
        trigger(Step::End, InterveningCondition::ToSolveCase {
            condition: CaseSolveCondition::ControlledPermanentColors { minimum: 5 },
        }),
        vec![], vec![Operation::SolveCase],
    ));
    let keywords = vec![Keyword::Flying, Keyword::DoubleStrike, Keyword::Vigilance];
    enchantment.abilities.push(fixture_ability(
        format!("{CASE}:combat-grant"),
        trigger(Step::BeginningCombat, InterveningCondition::CaseSolved),
        vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, ..Default::default()
        } }],
        vec![Operation::ModifyTarget {
            target: 0, modifier: Modifier { keywords: keywords.clone(), ..Default::default() },
            condition: None,
        }],
    ));
    let mut invalid = enchantment.clone();
    invalid.abilities.last_mut().unwrap().targets = vec![TargetRequirement::Creature];
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![invalid]).is_err());
    let anthem = serde_json::from_value(serde_json::json!({
        "base": {
            "recipients": {"kind":"battlefield", "predicate": {
                "zones":["battlefield"], "controller":"context_controller", "types_all":["creature"]
            }},
            "modifier":{"power":1,"toughness":0}
        },
        "condition":{"kind":"source_case_solved"}
    })).unwrap();
    enchantment.abilities.push(fixture_ability(
        format!("{CASE}:anthem"), AbilityKind::QualifiedContinuous { modifier: anthem },
        vec![], vec![],
    ));
    let mut non_case = enchantment.clone();
    non_case.abilities.retain(|ability| matches!(ability.kind,
        AbilityKind::Spell | AbilityKind::QualifiedContinuous { .. }));
    non_case.subtypes.clear();
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![non_case]).is_err());

    let mut creature = card(ELVES, "Five-color creature", CardType::Creature, ManaColor::Green);
    creature.colors = vec![ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green];
    creature.color_identity = creature.colors.clone();
    let mut bounce = card(BOLT, "Permanent return", CardType::Instant, ManaColor::Blue);
    bounce.mana_cost = Some(fixed_cost(0));
    bounce.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], ..Default::default()
    } }];
    bounce.abilities[0].instructions = vec![Operation::ReturnToHand { target: 0 }];

    let mut game = v6_game(
        vec![enchantment, creature, bounce,
            card(ISAMARU, "Opposing creature", CardType::Creature, ManaColor::White),
            card(PLAINS, "Plains", CardType::Land, ManaColor::White)],
        vec![fixture_card(CASE, A, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield), fixture_card(BOLT, A, Zone::Hand),
            fixture_card(PLAINS, A, Zone::Library), fixture_card(PLAINS, B, Zone::Library)],
    );
    fn advance(game: &mut Game, until: impl Fn(&Game) -> bool) {
        for _ in 0..128 {
            if until(game) { return; }
            let actor = game.decision_owner().unwrap();
            let command = command(game, actor, |action| matches!(action,
                Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
            game.submit(&command).unwrap();
        }
        panic!("expected phase was not reached");
    }

    let source = stable_object(&game, CASE);
    let receiver = stable_object(&game, ELVES);
    let foe = stable_object(&game, ISAMARU);
    advance(&mut game, |game| turn(&game.state).step == Step::BeginningCombat);
    assert!(!game.state.object(source).unwrap().permanent_statuses().case_solved);
    assert!(!decision(&game, A).offers.iter().any(|offer| matches!(offer.action, Action::ChooseTriggerTargets { .. })));
    let power = |game: &Game, object| current_characteristics(&game.state, &game.catalog, object)
        .unwrap().unwrap().power;
    assert_eq!(power(&game, receiver), Some(2));
    advance(&mut game, |game| game.state.object(source).unwrap().permanent_statuses().case_solved);
    assert_eq!(power(&game, receiver), Some(3));
    assert_eq!(power(&game, foe), Some(2));
    let nominate = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
    advance(&mut game, |game| {
        game.decision_owner() == Some(A) && decision(game, A).offers.iter().any(|offer| nominate(&offer.action))
    });
    assert_eq!(turn(&game.state).active, A);
    assert_eq!(turn(&game.state).step, Step::BeginningCombat);
    let before = game.snapshot();
    let invalid = command(&game, A, nominate, vec![target(Target::Object { object: foe })]);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(game.snapshot(), before);
    let select = command(&game, A, nominate, vec![target(Target::Object { object: receiver })]);
    let mut restored = Game::restore(Arc::clone(&game.catalog), before).unwrap();
    assert_eq!(game.submit(&select).unwrap().events, restored.submit(&select).unwrap().events);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: source })]);
    assert_eq!(game.submit(&cast).unwrap().events, restored.submit(&cast).unwrap().events);
    for actor in [A, B, A, B] {
        assert_eq!(pass(&mut game, actor).events, pass(&mut restored, actor).events);
    }
    assert_eq!(game.snapshot(), restored.snapshot());
    let case_card = game.state.card(source.id).unwrap();
    assert_eq!(case_card.zone, Zone::Hand);
    assert!(!case_card.permanent_statuses().case_solved);
    assert_eq!(power(&game, receiver), Some(2));
    let facts = current_characteristics(&game.state, &game.catalog, receiver).unwrap().unwrap();
    assert!(keywords.into_iter().all(|keyword| facts.has_keyword(keyword)));
}
