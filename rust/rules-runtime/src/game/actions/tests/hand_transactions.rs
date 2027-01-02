#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::{HandSelection, Keyword, TriggerEvent, fixture_ability};
use crate::game::artifacts::action_targets::{TargetGroup,TargetGroupId,TargetCount};
use crate::game::artifacts::instruction::AnnouncedTargetMove;
use crate::game::artifacts::quantity::{AmountArithmetic,AmountExpr,ObjectRead,QueryDomain,QueryQuantity,QueryReduction,ZoneScope};
use crate::game::combat::declaration_slot_id;
use crate::game::events::{Cardinality,EventKind,SelfCombatDamageRecipient,SourceRoster,Subscription,Timing};
use crate::game::layers::HandLimit;
use crate::game::state::ObjectId;

const SOURCE:&str = "fc55ebc4-3158-4d98-a16f-58f1ca900001";

#[test]
fn sacrificed_hand_refill_shuffles_selected_cards_privately_and_draws_committed_count() {
    let mut artifact=card(SOURCE,"Private refill",CardType::Artifact,ManaColor::Colorless);
    let mut activation=ActivationSpec::from_v1(ManaColor::Colorless);
    activation.result=ActivationResult::Stack;
    activation.cost.sacrifice_source=true;
    activation.cost.mana=fixed_cost(2);
    artifact.abilities.push(fixture_ability(format!("{SOURCE}:refill"),AbilityKind::Activated {activation},vec![],
        vec![Operation::SelectFromHand {instruction:HandSelection::ShuffleSelectedThenDraw}]));
    for take in [0,2] {
        let mut game=v6_game(vec![artifact.clone(),card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red),
            card(FOREST,"Forest",CardType::Land,ManaColor::Green)],vec![
            fixture_card(SOURCE,A,Zone::Battlefield),fixture_card(MOUNTAIN,A,Zone::Battlefield),
            fixture_card(MOUNTAIN,A,Zone::Battlefield),fixture_card(FOREST,A,Zone::Hand),
            fixture_card(FOREST,A,Zone::Hand),fixture_card(FOREST,A,Zone::Library),
            fixture_card(FOREST,A,Zone::Library),fixture_card(FOREST,B,Zone::Hand),
        ]);
        let activation=command(&game,A,|action|matches!(action,Action::Activate {ability,..} if ability.ends_with(":refill")),vec![]);
        game.submit(&activation).unwrap();
        assert_eq!(game.state.card(stable_object(&game,SOURCE).id).unwrap().zone,Zone::Graveyard);
        pass(&mut game,A);pass(&mut game,B);
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
        let choices = |objects:&[ObjectId]| objects.iter().map(|&id|ChoiceValue::Target {
            target:Target::Object {object:restored.state.card(id).unwrap().reference()}
        }).collect();
        let valid=command(&restored,A,|action| *action==Action::Choose,
            vec![choice("selection_cards",choices(&restored.state.objects_in(A,Zone::Hand)[..take]))]);
        let invalid=command(&restored,A,|action| *action==Action::Choose,
            vec![choice("selection_cards",choices(restored.state.objects_in(B,Zone::Hand)))]);
        reject_unchanged(&mut restored,&invalid,ErrorCode::InvalidSelection);
        reject_unchanged(&mut restored,&Command {pilot:B,..valid.clone()},ErrorCode::ForeignPilot);
        let outcome=restored.submit(&valid).unwrap();
        assert_eq!(outcome.events.iter().filter(|event| matches!(event.kind,EventKind::LibraryShuffled {owner:A})).count(),1);
        assert_eq!(restored.state.objects_in(A,Zone::Hand).len(),2);
        assert_eq!(restored.state.objects_in(B,Zone::Hand).len(),1);
    }
}

#[test]
fn activated_x_creature_return_pays_fixed_discard_and_consumes_every_target() {
    use crate::game::artifacts::selected_cost::{PayerAccess,SelectedOperation,SourceRelation};
    let mut source=card(SOURCE,"Activated return",CardType::Creature,ManaColor::Blue);
    source.keywords.push(Keyword::Haste);
    let mut activation=ActivationSpec::from_v1(ManaColor::Blue);
    activation.result=ActivationResult::Stack;
    activation.cost.mana.colored[ManaColor::Blue.index()]=1;
    let mut ability=fixture_ability(format!("{SOURCE}:return"),AbilityKind::Activated {activation},vec![],
        vec![Operation::MoveAnnouncedTargets {movement:AnnouncedTargetMove::BattlefieldToOwnerHand}]);
    ability.target_groups=vec![TargetGroup::new(TargetGroupId(0),TargetRequirement::Creature,
        TargetCount::AnnouncedX {minimum:0,coefficient:1,up_to:false})];
    ability.costs=Some(CostSpec {x_units:1,objects:vec![ObjectCost::Selected {term:SelectedCost {
        operation:SelectedOperation::Discard,access:PayerAccess::OwnHand,source_relation:SourceRelation::Eligible,
        count:2,predicate:None,
    }}],..Default::default()});
    source.abilities.push(ability);

    let mut fixtures=vec![fixture_card(SOURCE,A,Zone::Battlefield),fixture_card(ELVES,A,Zone::Battlefield),
        fixture_card(ISAMARU,B,Zone::Battlefield),fixture_card(FOREST,A,Zone::Hand),fixture_card(FOREST,A,Zone::Hand)];
    fixtures.extend((0..3).map(|_|fixture_card(PLAINS,A,Zone::Battlefield)));
    let mut game=v6_game(vec![source,card(ELVES,"Friendly creature",CardType::Creature,ManaColor::Green),
        card(ISAMARU,"Opponent creature",CardType::Creature,ManaColor::White),
        card(PLAINS,"Island",CardType::Land,ManaColor::Blue),
        card(FOREST,"Forest",CardType::Land,ManaColor::Green)],fixtures);
    let a=stable_object(&game,ELVES); let b=stable_object(&game,ISAMARU);
    let selected=game.state.objects_in(A,Zone::Hand).iter().map(|&id|ChoiceValue::CostObject {
        object:game.state.card(id).unwrap().reference(),
    }).collect::<Vec<_>>();
    let declare=|objects:Vec<ObjectRef>| command(&game,A,|action|matches!(action,Action::Activate {ability,..} if ability.ends_with(":return")),
        vec![choice("x",vec![ChoiceValue::Number {value:2}]),choice("cost_0",selected.clone()),
            choice("target_group_0",objects.into_iter().map(|object|ChoiceValue::Target {target:Target::Object {object}}).collect())]);
    let missing=declare(vec![a]); let exact=declare(vec![a,b]);
    reject_unchanged(&mut game,&missing,ErrorCode::InvalidSelection);
    game.submit(&exact).unwrap();
    assert_eq!(game.state.objects_in(A,Zone::Graveyard).len(),2);
    assert!(game.state.object(stable_object(&game,SOURCE)).unwrap().tapped);
    let receipt = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(receipt.declaration.announced_x, Some(2));
    assert_eq!(receipt.mana_spent[ManaColor::Blue.index()], 3);
    assert_eq!(receipt.declaration.target_groups[0].count, 2);
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    for pilot in [A,B] {
        assert_eq!(pass(&mut game,pilot).events,pass(&mut restored,pilot).events);
    }
    assert_eq!(restored.state.card(a.id).unwrap().zone,Zone::Hand);
    assert_eq!(restored.state.card(b.id).unwrap().zone,Zone::Hand);
    assert_eq!(snapshot(&game),snapshot(&restored));
}

#[test]
fn own_hand_plus_one_draw_grants_a_seat_scoped_persistent_unlimited_hand() {
    let mut spell=card(SOURCE,"Hand restoration",CardType::Sorcery,ManaColor::Blue);
    spell.abilities[0].instructions=vec![Operation::DrawAmount {amount:AmountExpr::Adjusted {
        expr:Box::new(AmountExpr::PublicQuery {quantity:QueryQuantity {domain:QueryDomain::Hand {scope:ZoneScope::Controller},
            predicate:ObjectPredicate {zones:vec![Zone::Hand],..Default::default()},reduction:QueryReduction::Count},read:ObjectRead::Current}),
        arithmetic:AmountArithmetic {offset:1,..Default::default()},
    }},Operation::GrantUnlimitedHandSizeForGame];
    let mut fixtures=vec![fixture_card(SOURCE,A,Zone::Hand),fixture_card(PLAINS,A,Zone::Battlefield)];
    fixtures.extend((0..4).map(|_|fixture_card(FOREST,A,Zone::Hand)));
    fixtures.extend((0..12).map(|_|fixture_card(FOREST,A,Zone::Library)));
    let mut game=v6_game(vec![spell,card(PLAINS,"Island",CardType::Land,ManaColor::Blue),
        card(FOREST,"Forest",CardType::Land,ManaColor::Green)],fixtures);
    let cast=command(&game,A,|action|matches!(action,Action::Cast {..}),vec![]);
    game.submit(&cast).unwrap();pass(&mut game,A);pass(&mut game,B);
    let restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    assert_eq!(restored.state.objects_in(A,Zone::Hand).len(),9);
    assert_eq!(crate::game::layers::hand_limit(&restored.state,&restored.catalog,A).unwrap(),HandLimit::Unlimited);
    assert_eq!(crate::game::layers::hand_limit(&restored.state,&restored.catalog,B).unwrap(),HandLimit::Limited(7));
}

#[test]
fn combat_d20_draw_and_hand_limit_share_one_restored_occurrence() {
    let mut creature=card(SOURCE,"Combat hand roller",CardType::Creature,ManaColor::Green);
    creature.keywords.push(Keyword::Haste);
    let ability=fixture_ability(format!("{SOURCE}:hit"),AbilityKind::Triggered {event:TriggerEvent::Subscription(Subscription {
        source:SourceRoster::Battlefield,timing:Timing::SelfCombatDamage {recipient:SelfCombatDamageRecipient::Player,opponents_only:false},
        cardinality:Cardinality::EachMember,limit:None,intervening:None,
    })},vec![],vec![Operation::DrawBySelfCombatD20,Operation::GrantUnlimitedHandSizeForGame]);
    let mut wrong=creature.clone(); let mut wrong_ability=ability.clone();
    wrong_ability.kind=AbilityKind::Triggered {event:TriggerEvent::SelfAttacked};
    wrong.abilities.push(wrong_ability);
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong]).is_err());
    creature.abilities.push(ability);
    let mut fixtures=vec![fixture_card(SOURCE,A,Zone::Battlefield)];
    fixtures.extend((0..22).map(|_|fixture_card(FOREST,A,Zone::Library)));
    let mut game=v6_game(vec![creature,card(FOREST,"Forest",CardType::Land,ManaColor::Green)],fixtures);
    for _ in 0..36 {
        let actor=game.decision_owner().unwrap();
        if decision(&game,actor).offers.iter().any(|offer|offer.action==Action::DeclareAttackers) {break;}
        pass(&mut game,actor);
    }
    let source=stable_object(&game,SOURCE);
    let attack=command(&game,A,|action|*action==Action::DeclareAttackers,vec![choice(&declaration_slot_id(source),
        vec![ChoiceValue::Target {target:Target::Player {seat:B}}])]);
    game.submit(&attack).unwrap();
    let mut replay=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    let mut results=vec![];
    for _ in 0..36 {
        let actor=game.decision_owner().unwrap();
        let sent=command(&game,actor,|action|matches!(action,Action::Pass|Action::DeclareBlockers),vec![]);
        let transition=game.submit(&sent).unwrap();
        assert_eq!(transition.events,replay.submit(&sent).unwrap().events);
        results.extend(transition.events.iter().filter_map(|row| match row.kind {
            EventKind::DieRolled {source:actual,roller:A,sides:20,result,..} if actual==source => Some(result),
            _=>None,
        }));
        if !results.is_empty() {break;}
    }
    assert_eq!(results.len(),1);
    assert_eq!(game.state.objects_in(A,Zone::Hand).len(),usize::from(results[0]));
    assert_eq!(snapshot(&game),snapshot(&replay));
    assert_eq!(crate::game::layers::hand_limit(&game.state,&game.catalog,A).unwrap(),HandLimit::Unlimited);
}

#[test]
fn private_attack_entries_keep_the_exact_eligible_card_and_choose_a_distinct_defender() {
    use crate::game::artifacts::private_selection::HandAttackerFilter;
    use crate::game::events::AttackSubject;
    const C:SeatId=SeatId(2);
    for (filter,subject,subtype) in [
        (HandAttackerFilter::Subtype {subtype:"soldier".into()},AttackSubject::Source,"soldier"),
        (HandAttackerFilter::Subtype {subtype:"dragon".into()},AttackSubject::SourceWithMinTotalPower {minimum:6},"dragon"),
        (HandAttackerFilter::AttackingCreatureCount,AttackSubject::Source,"elf"),
    ] {
        let mut source=card(SOURCE,"Private entry attack trigger",CardType::Creature,ManaColor::Green);
        source.power=Some(6); source.keywords.push(Keyword::Haste);
        source.abilities.push(fixture_ability(format!("{SOURCE}:attack"),AbilityKind::Triggered {event:
            TriggerEvent::Subscription(Subscription {source:SourceRoster::Battlefield,timing:Timing::Attack {subject},
                cardinality:Cardinality::EachMember,limit:None,intervening:None})},vec![],
            vec![Operation::SelectFromHand {instruction:HandSelection::PutAttacking {filter}}]));
        let mut eligible=card(ELVES,"Eligible creature",CardType::Creature,ManaColor::Green);
        eligible.subtypes=vec![subtype.into()];
        let mut wrong=card(ISAMARU,"Nonmatching expensive creature",CardType::Creature,ManaColor::White);
        wrong.subtypes=vec!["bear".into()]; wrong.mana_cost=Some(fixed_cost(2));
        let catalog=Arc::new(crate::game::artifacts::fixture_catalog_v6(vec![source,eligible,wrong]).unwrap());
        let mut game=Game::from_checked_fixture(Arc::clone(&catalog),Fixture {
            game_id:"private-attacking-entry".into(),seed:121,first_player:A,config:GameConfig::default(),
            players:[A,B,C].map(|seat|FixturePlayer {life:40,label:format!("Pilot {}",seat.0)}).to_vec(),
            cards:vec![fixture_card(SOURCE,A,Zone::Battlefield),fixture_card(ELVES,A,Zone::Hand),
                fixture_card(ISAMARU,A,Zone::Hand)],
        }).unwrap();
        for _ in 0..38 {
            let actor=game.decision_owner().unwrap();
            if decision(&game,actor).offers.iter().any(|offer|offer.action==Action::DeclareAttackers) {break;}
            pass(&mut game,actor);
        }
        let source=stable_object(&game,SOURCE);
        let entrant=stable_object(&game,ELVES);
        let wrong=stable_object(&game,ISAMARU);
        let attack=command(&game,A,|action|*action==Action::DeclareAttackers,vec![choice(&declaration_slot_id(source),
            vec![ChoiceValue::Target {target:Target::Player {seat:B}}])]);
        game.submit(&attack).unwrap();
        for _ in 0..16 {
            let actor=game.decision_owner().unwrap();
            if decision(&game,actor).offers.iter().any(|offer|offer.action==Action::Choose) {break;}
            pass(&mut game,actor);
        }
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let mut restored=Game::restore(catalog,game.snapshot()).unwrap();
        let declare=|object,seat|command(&restored,A,|action|*action==Action::Choose,vec![
            choice("selection_cards",vec![ChoiceValue::Target {target:Target::Object {object}}]),
            choice("hand_attack_aim",vec![ChoiceValue::Target {target:Target::Player {seat}}]),
        ]);
        let bad=declare(wrong,C);
        let friendly=declare(entrant,A);
        let good=declare(entrant,C);
        reject_unchanged(&mut restored,&bad,ErrorCode::InvalidSelection);
        reject_unchanged(&mut restored,&friendly,ErrorCode::InvalidSelection);
        reject_unchanged(&mut restored,&Command {pilot:B,..good.clone()},ErrorCode::ForeignPilot);
        restored.submit(&good).unwrap();
        let arrived=restored.state.card(entrant.id).unwrap();
        assert_eq!(arrived.zone,Zone::Battlefield);
        assert!(arrived.tapped && arrived.reference()!=entrant);
        assert!(restored.state.combat().attacks().any(|assignment|
            assignment.attacker==arrived.reference() && assignment.defender==C));
    }
}
