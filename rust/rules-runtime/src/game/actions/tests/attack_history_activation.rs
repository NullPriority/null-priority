use super::*;
use crate::game::artifacts::{Keyword, fixture_ability, quantity::PublicCondition};
use crate::game::combat::declaration_slot_id;

#[test]
fn exact_two_attackers_open_the_paid_draw_after_committed_combat() {
    const SOURCE: &str = "0958f927-ba75-4117-9c54-af425897cc66";
    let mut source = card(SOURCE, "Attack history land", CardType::Land, ManaColor::White);
    source.basic = false;
    source.legendary = true;
    source.subtypes.clear();
    let mut activation = ActivationSpec::from_v1(ManaColor::White);
    activation.result = ActivationResult::Stack;
    activation.timing = ActivationTiming::Priority;
    activation.cost.mana.generic = 1;
    activation.cost.mana.colored[ManaColor::White.index()] = 1;
    activation.requirements.condition = Some(PublicCondition::ControllerAttackedWithTwoDistinctCreatures);
    let draw = format!("{SOURCE}:draw");
    source.abilities.push(fixture_ability(draw.clone(), AbilityKind::Activated { activation },
        vec![], vec![Operation::Draw { amount: 1 }]));
    let mut creature = card(ELVES, "Hasty attacker", CardType::Creature, ManaColor::Green);
    creature.keywords = vec![Keyword::Haste];

    for count in [1, 2] {
        let mut fixtures = vec![fixture_card(SOURCE, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Battlefield), fixture_card(PLAINS, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Library)];
        fixtures.extend((0..count).map(|_| fixture_card(ELVES, A, Zone::Battlefield)));
        let mut game = v6_game(vec![source.clone(), creature.clone(),
            card(PLAINS, "Plains", CardType::Land, ManaColor::White)], fixtures);
        let draw_offer = |action: &Action| matches!(action, Action::Activate { ability, .. } if ability == &draw);
        assert!(!decision(&game, A).offers.iter().any(|offer| draw_offer(&offer.action)));
        for _ in 0..36 {
            let actor = game.decision_owner().unwrap();
            if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
                break;
            }
            pass(&mut game, actor);
        }
        let attackers = game.state.battlefield().filter(|permanent| permanent.definition == ELVES)
            .map(|permanent| choice(&declaration_slot_id(permanent.reference()),
                vec![ChoiceValue::Target { target: Target::Player { seat: B } }]))
            .collect();
        let attack = command(&game, A, |action| *action == Action::DeclareAttackers, attackers);
        game.submit(&attack).unwrap();

        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let offered = decision(&restored,A).offers.iter().any(|offer| draw_offer(&offer.action));
        assert_eq!(offered, count == 2);
        if offered {
            let prior_hand = restored.state.objects_in(A, Zone::Hand).len();
            let payment = command(&restored, A, draw_offer, vec![]);
            restored.submit(&payment).unwrap();
            let land = stable_object(&restored, SOURCE);
            assert!(restored.state.object(land).unwrap().tapped);
            let paid = crate::game::scheduler::stack(&restored.state).last().unwrap().paid_cost.as_ref().unwrap();
            assert_eq!(paid.mana_spent.iter().sum::<u32>(), 2);
            pass(&mut restored, A);
            pass(&mut restored, B);
            assert_eq!(restored.state.objects_in(A, Zone::Hand).len(), prior_hand + 1);
        }
    }
}
