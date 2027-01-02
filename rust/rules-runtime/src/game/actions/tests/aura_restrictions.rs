#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::artifacts::ControllerRelation;
use super::*;

#[test]
fn aura_rechecks_other_live_attachment_through_cast_response_and_sba() {
    use crate::game::artifacts::attachment::{AuraEnchant, creature_predicate};
    use crate::game::artifacts::object_predicate::ObjectStatePredicate;
    use crate::game::state::AttachmentTarget;

    const ANCHOR: &str = "46000000-0000-4000-8000-0000000000b1";
    const CONDITIONAL: &str = "46000000-0000-4000-8000-0000000000b2";
    let enchantment = |id: &str, label, requires_other| {
        let mut aura = card(id, label, CardType::Enchantment, ManaColor::White);
        aura.subtypes = vec!["aura".into()];
        aura.mana_cost = Some(fixed_cost(0));
        let mut predicate = creature_predicate(ControllerRelation::Any, true);
        if requires_other {
            predicate.state_predicate = Some(ObjectStatePredicate {
                other_aura: true,
                ..Default::default()
            });
        }
        let spec = AuraEnchant {
            ability: format!("{id}:static:front:n1"),
            predicate: Some(predicate),
            player: None,
        };
        aura.abilities[0].targets = vec![spec.target_requirement()];
        aura.aura_enchant = Some(spec);
        aura
    };
    let mut removal = card(BOLT, "Destroy an enchantment", CardType::Instant, ManaColor::White);
    removal.mana_cost = Some(fixed_cost(0));
    removal.abilities[0].targets = vec![TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Enchantment],
            ..Default::default()
        },
    }];
    removal.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
    let mut game = v6_game(vec![
        enchantment(ANCHOR, "Anchor Aura", false),
        enchantment(CONDITIONAL, "Dependent Aura", true),
        card(ELVES, "Parent creature", CardType::Creature, ManaColor::Green),
        card(ISAMARU, "Bare creature", CardType::Creature, ManaColor::White),
        removal,
    ], vec![
        fixture_card(ANCHOR, A, Zone::Hand),
        fixture_card(CONDITIONAL, A, Zone::Hand),
        fixture_card(BOLT, B, Zone::Hand),
        fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(ISAMARU, A, Zone::Battlefield),
    ]);
    let bearer = stable_object(&game, ELVES);
    let bare = stable_object(&game, ISAMARU);
    let dependent = stable_object(&game, CONDITIONAL);
    let is_cast = |reference| move |action: &Action| matches!(action,
        Action::Cast { source, .. } if *source == reference);
    let announced = |game: &Game, seat, reference, receiver| {
        command(game, seat, is_cast(reference), vec![target(Target::Object { object: receiver })])
    };
    assert!(!decision(&game, A).offers.iter().any(|offer| is_cast(dependent)(&offer.action)));
    let anchor = stable_object(&game, ANCHOR);
    game.submit(&announced(&game, A, anchor, bearer)).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);

    let anchor = stable_object(&game, ANCHOR);
    let cast_decision = decision(&game, A);
    let offer = cast_decision.offers.iter().find(|offer| is_cast(dependent)(&offer.action)).unwrap();
    let targets = &offer.choices.iter().find(|slot| slot.id == "target_0").unwrap().options;
    let target_option = |object| ChoiceValue::Target { target: Target::Object { object } };
    assert!(targets.contains(&target_option(bearer)));
    assert!(!targets.contains(&target_option(bare)));
    let before = snapshot(&game);
    assert!(game.submit(&announced(&game, A, dependent, bare)).is_err());
    assert_eq!(snapshot(&game), before);
    game.submit(&announced(&game, A, dependent, bearer)).unwrap();
    let mut interrupted = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();

    pass(&mut game, A);
    pass(&mut game, B);
    let attached = stable_object(&game, CONDITIONAL);
    assert_eq!(game.state.object(attached).unwrap().attached_to, Some(AttachmentTarget::Object(bearer)));
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let remove_anchor = |game: &mut Game| {
        let removal = stable_object(game, BOLT);
        game.submit(&announced(game, B, removal, anchor)).unwrap();
        for seat in [B, A] {
            pass(game, seat);
        }
    };
    pass(&mut game, A);
    pass(&mut restored, A);
    remove_anchor(&mut game);
    remove_anchor(&mut restored);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.object(stable_object(&game, CONDITIONAL)).unwrap().zone, Zone::Graveyard);

    pass(&mut interrupted, A);
    remove_anchor(&mut interrupted);
    pass(&mut interrupted, A);
    pass(&mut interrupted, B);
    assert_eq!(interrupted.state.object(stable_object(&interrupted, CONDITIONAL)).unwrap().zone, Zone::Graveyard);
    assert!(interrupted.state.object(bearer).unwrap().attachments.is_empty());
}
