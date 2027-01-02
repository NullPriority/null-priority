#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::{LibraryInstruction, LibrarySelection, fixture_ability};

#[test]
fn private_land_look_routes_exact_card_tapped_or_bottom_across_restore() {
    let mut lantern = card(BOLT,"Private land selection",CardType::Artifact,ManaColor::Colorless);
    let mut activation = ActivationSpec::from_v1(ManaColor::White);
    activation.cost.mana = fixed_cost(4);
    activation.result = ActivationResult::Stack;
    lantern.abilities.push(fixture_ability(format!("{BOLT}:look"),AbilityKind::Activated { activation },
        vec![],vec![Operation::Library { instruction:LibraryInstruction::Selection {
            selection:LibrarySelection::TopLandTappedOrBottom,
        }}]));
    for (definition,selection) in [(FOREST,"battlefield_tapped"),(FOREST,"bottom"),(ELVES,"bottom"),(ELVES,"keep")] {
        let mut fixtures = vec![fixture_card(BOLT,A,Zone::Battlefield),
            fixture_card(definition,A,Zone::Library),fixture_card(definition,A,Zone::Library)];
        fixtures.extend((0..4).map(|_|fixture_card(MOUNTAIN,A,Zone::Battlefield)));
        let mut game = v6_game(vec![lantern.clone(),
            card(FOREST,"Forest",CardType::Land,ManaColor::Green),
            card(ELVES,"Elf",CardType::Creature,ManaColor::Green),
            card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red)],fixtures);
        let prior = game.state.scry_candidates(A,2).unwrap();
        let look = command(&game,A,|action| matches!(action,Action::Activate { ability,.. } if ability.ends_with(":look")),vec![]);
        game.submit(&look).unwrap();
        assert!(game.state.object(stable_object(&game,BOLT)).unwrap().tapped);
        pass(&mut game,A);
        let resolve = pass(&mut game,B);
        assert!(!resolve.events.iter().any(|event| matches!(&event.kind,events::EventKind::LibraryTopRevealed { .. })));
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let mut restored = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
        let make_choice = |option:&str| command(&restored,A,|action| *action==Action::Choose,
            vec![choice("selection_cards",vec![ChoiceValue::Option { id:option.into() }])]);
        let legal = make_choice(selection);
        let own = restored.observe(Viewer::Seat(A)).unwrap();
        let projection = crate::game::view::browser::capture(&own).unwrap();
        let previews = projection["decision"]["ctx"]["preview_cards"].as_array().unwrap();
        assert_eq!(previews.len(),1);
        assert_eq!(previews[0]["n"], if definition == ELVES { "Elf" } else { "Forest" });
        let foreign = crate::game::view::browser::capture(&restored.observe(Viewer::Seat(B)).unwrap()).unwrap();
        assert!(foreign["decision"].is_null());
        let mut browser = Game::restore(Arc::clone(&restored.catalog),restored.snapshot()).unwrap();
        let browser_reply = |value| serde_json::to_vec(&serde_json::json!({
            "expected_revision":legal.expected_revision,"decision_id":legal.decision_id,
            "offer_id":legal.offer_id,"choices":{"selection_cards":[value]}
        })).unwrap();
        let checkpoint = browser.snapshot();
        assert_eq!(crate::game::view::browser::submit(&mut browser,A,
            &browser_reply(previews[0]["id"].as_str().unwrap())).unwrap_err().code,ErrorCode::InvalidSelection);
        assert_eq!(browser.snapshot(),checkpoint);
        crate::game::view::browser::submit(&mut browser,A,&browser_reply(selection)).unwrap();
        if definition==ELVES {
            let wrong = make_choice("battlefield_tapped");
            reject_unchanged(&mut restored,&wrong,ErrorCode::InvalidSelection);
        }
        reject_unchanged(&mut restored,&Command { pilot:B,..legal.clone() },ErrorCode::ForeignPilot);
        restored.submit(&legal).unwrap();
        assert_eq!(browser.snapshot(),restored.snapshot());
        match selection {
            "battlefield_tapped" => {
                let arrived = restored.state.card(prior[0].id).unwrap();
                assert_eq!(arrived.zone,Zone::Battlefield);
                assert!(arrived.tapped);
                assert_ne!(arrived.reference(),prior[0]);
                assert_eq!(restored.state.scry_candidates(A,1).unwrap(),prior[1..]);
            }
            "bottom" => assert_eq!(restored.state.scry_candidates(A,2).unwrap(),vec![prior[1],prior[0]]),
            "keep" => assert_eq!(restored.state.scry_candidates(A,2).unwrap(),prior),
            _ => unreachable!(),
        }
    }
}
