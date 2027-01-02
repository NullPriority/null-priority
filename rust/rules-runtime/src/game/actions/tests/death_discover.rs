#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::{
    TriggerEvent, fixture_ability,
    quantity::{AmountExpr, EffectiveStat, ObjectRead},
    recipient::{OptionalControlled, RecipientRef},
};
use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};

#[test]
fn optional_death_discover_uses_last_toughness_and_restores_exact_hit() {
    let mut egg = card(ELVES,"Death discover source",CardType::Creature,ManaColor::Green);
    egg.toughness = Some(3);
    let trigger = fixture_ability(format!("{ELVES}:death"), AbilityKind::Triggered {
        event:TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield, cardinality:Cardinality::EachMember, limit:None,
            intervening:None, timing:Timing::Zone {
                transition:ZoneTiming::Dies, subject:SubjectRelation::Source,
                predicate:ObjectPredicate { zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],..Default::default() },
                token:None,mana_value_at_most:None,equipped:None,
            },
        }),
    },vec![],vec![Operation::OptionalControlled { optional:OptionalControlled {
        actor:RecipientRef::Controller,
        body:vec![Operation::Discover {
            amount:AmountExpr::SourceStat { characteristic:EffectiveStat::Toughness, read:ObjectRead::CurrentOrDeparture },
            tapped_treasure_difference:None,
        }],
    }}]);
    let mut wrong_source = egg.clone();
    let mut entry_trigger = trigger.clone();
    entry_trigger.kind = AbilityKind::Triggered { event:TriggerEvent::SelfEnteredBattlefield };
    wrong_source.abilities.push(entry_trigger);
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong_source]).is_err());
    let mut wrong_amount = egg.clone();
    let mut wrong = trigger.clone();
    let Operation::OptionalControlled {optional} = &mut wrong.instructions[0] else { unreachable!() };
    let Operation::Discover {amount,..} = &mut optional.body[0] else { unreachable!() };
    *amount = AmountExpr::SourceStat { characteristic:EffectiveStat::Power, read:ObjectRead::CurrentOrDeparture };
    wrong_amount.abilities.push(wrong);
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong_amount]).is_err());
    let mut trailing = egg.clone();
    let mut wrong = trigger.clone();
    wrong.instructions.push(Operation::Draw { amount: 1 });
    trailing.abilities.push(wrong);
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![trailing]).is_err());
    egg.abilities.push(trigger);

    let mut removal = card(BOLT,"Destroy spell",CardType::Instant,ManaColor::Red);
    removal.abilities[0].targets = vec![TargetRequirement::Creature];
    removal.abilities[0].instructions = vec![Operation::Destroy { target:0 }];
    for (cost, accept, cast_hit, targeted) in [
        (3, true, false, false), (4, true, false, false), (3, false, false, false),
        (3, true, true, false), (3, true, true, true),
    ] {
        let kind = if targeted { CardType::Instant } else { CardType::Creature };
        let mut hit = card(ISAMARU,"Potential Discover hit",kind,ManaColor::White);
        hit.mana_cost = Some(fixed_cost(cost));
        if targeted {
            hit.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
            hit.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 2 }];
        }
        let mut game = v6_game(vec![egg.clone(),removal.clone(),hit,card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red)],
            vec![fixture_card(ELVES,A,Zone::Battlefield),fixture_card(ISAMARU,A,Zone::Library),
                fixture_card(BOLT,A,Zone::Hand),fixture_card(MOUNTAIN,A,Zone::Battlefield)]);
        let victim = stable_object(&game,ELVES);
        let cast = command(&game,A,|action| matches!(action,Action::Cast { .. }),
            vec![target(Target::Object { object:victim })]);
        game.submit(&cast).unwrap();
        for _ in 0..2 { pass(&mut game,A); pass(&mut game,B); }
        let mut restored = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
        let branch = command(&restored,A,|action| *action==Action::Choose,vec![choice("optional_effect",
            vec![ChoiceValue::Option { id:if accept {"apply"} else {"decline"}.into() }])]);
        reject_unchanged(&mut restored,&Command { pilot:B,..branch.clone() },ErrorCode::ForeignPilot);
        restored.submit(&branch).unwrap();
        if accept && cost == 3 {
            let mut restored = Game::restore(Arc::clone(&restored.catalog),restored.snapshot()).unwrap();
            use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
            use crate::game::effects::discover::authorized_exile_hit;
            let resolver = &crate::game::scheduler::stack(&restored.state)[0];
            let parent = resolver.id;
            let announcement = resolver.public_announcement.unwrap();
            let root = InstructionPath::flat(0).unwrap();
            let nested = root.child(InstructionBranch::Optional, 0).unwrap();
            let hit = stable_object(&restored, ISAMARU);
            assert_eq!(authorized_exile_hit(&restored.state,parent,announcement,&nested,hit,3),Some(A));
            assert_eq!(authorized_exile_hit(&restored.state,parent,announcement,&root,hit,3),None);
            assert_eq!(restored.state.object(hit).unwrap().zone, Zone::Exile);
            if targeted {
                let choose = |seat| command(&restored,A,
                    |action| matches!(action,Action::Cast { source,.. } if *source==hit),
                    vec![target(Target::Player { seat })]);
                let denied = choose(A);
                let accepted = choose(B);
                let before = restored.snapshot();
                assert!(restored.submit(&denied).is_err());
                assert_eq!(restored.snapshot(),before);
                restored.submit(&accepted).unwrap();
            } else {
                let choice = command(&restored,A,|action| *action==Action::Choose,vec![choice("discover_cast",
                    vec![ChoiceValue::Option { id:if cast_hit {"cast"} else {"hand"}.into() }])]);
                restored.submit(&choice).unwrap();
            }
            if cast_hit {
                let mut after = Game::restore(Arc::clone(&restored.catalog),restored.snapshot()).unwrap();
                let [child] = crate::game::scheduler::stack(&after.state) else {
                    panic!("only the discovered spell remains after the optional trigger settles");
                };
                assert_ne!(child.id,parent);
                assert_eq!(child.object.source.unwrap().id,hit.id);
                let paid = child.paid_cost.as_ref().unwrap();
                assert_eq!(paid.mana_spent,[0;6]);
                assert_eq!(paid.declaration.cast_method,
                    crate::game::artifacts::cast_permissions::CastMethod::WithoutManaCost);
                assert_eq!(paid.declaration.resolution_parent,Some(parent));
                assert_eq!(child.object.targets, if targeted {vec![Target::Player {seat:B}]} else {vec![]});
                assert!(after.state.play_permission(A,hit).is_none());
                pass(&mut after,A);
                pass(&mut after,B);
                if targeted {
                    assert_eq!(after.state.player(B).unwrap().life,38);
                } else {
                    assert_eq!(after.state.card(hit.id).unwrap().zone,Zone::Battlefield);
                }
            } else {
                assert_eq!(restored.state.objects_in(A,Zone::Hand).len(),1);
            }
            assert!(restored.state.objects_in(A,Zone::Exile).is_empty());
        } else {
            assert_eq!(restored.state.objects_in(A,Zone::Library).len(),1);
            assert!(restored.state.objects_in(A,Zone::Hand).is_empty());
        }
    }
}
