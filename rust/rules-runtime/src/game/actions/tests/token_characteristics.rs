#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::artifacts::TriggerEvent;
use super::*;
use crate::game::artifacts::continuous::{ContinuousModifier, QualifiedContinuousModifier};
use crate::game::artifacts::instruction::{CopySpecOrigin, TokenCopyException};
use crate::game::artifacts::quantity::{AmountExpr, EffectiveStat, ObjectRead};
use crate::game::artifacts::{Keyword, TokenDefinition, fixture_ability, fixture_catalog_v6_with_tokens};
use crate::game::combat::{declaration_slot_id, declaration_rules::DeclarationRestriction};
use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};

#[test]
fn dying_source_creates_its_last_power_in_tokens_with_intrinsic_block_prohibition() {
    let mut source = card(ELVES, "Dying source", CardType::Creature, ManaColor::Green);
    source.power = Some(3);
    let parent = format!("{ELVES}:trigger:front:n1");
    let token = format!("token:{parent}:0");
    source.abilities.push(fixture_ability(
        &parent, AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies, subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default() },
                token: None, mana_value_at_most: None, equipped: None,
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) }, vec![], vec![Operation::CreateTokenAmount {
            token: token.clone(),
            amount: AmountExpr::SourceStat { characteristic: EffectiveStat::Power, read: ObjectRead::CurrentOrDeparture },
            recipient: None, tapped: false, attacking: false, cleanup: None,
        }],
    ));
    let definition = TokenDefinition {
        id: token.clone(), parent_card: ELVES.into(), parent_ability: parent,
        instruction_path: None, definition_sha256: String::new(),
        name: "Creature Token".into(), card_types: vec![CardType::Creature], legendary: false,
        colors: vec![ManaColor::White], subtypes: vec!["tribble".into()], power: Some(1), toughness: Some(1), keywords: vec![],
        abilities: vec![fixture_ability(format!("{token}:declaration:0"), AbilityKind::QualifiedContinuous {
            modifier: QualifiedContinuousModifier {
                base: ContinuousModifier {
                    recipients: RecipientBinding::SourceObject {
                        predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature], ..Default::default() },
                    },
                    modifier: Default::default(),
                },
                condition: None, quantity: None, exclude_recipient_from_quantity: false,
                recipient_quantity: None, protection: vec![],
                declaration_rules: vec![DeclarationRestriction::CantBlock],
                form: None, form_changes: vec![], hexproof_from: vec![], hexproof_from_qualities: vec![],
                granted_abilities: vec![], all_creature_types: false, leveler_bands: None,
                station_symbols: None, control_change: None,
            },
        }, vec![], vec![])],
    };
    let mut destroy = card(BOLT, "Destroy creature", CardType::Sorcery, ManaColor::Black);
    destroy.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    destroy.abilities[0].targets = vec![TargetRequirement::Creature];
    destroy.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
    let mut attacker = card(ISAMARU, "Attacker", CardType::Creature, ManaColor::White);
    attacker.keywords.push(Keyword::Haste);
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![source, destroy, attacker], vec![definition]).unwrap());
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
        game_id: "source-death-power-tokens".into(), seed: 19, first_player: B, config: GameConfig::default(),
        players: [A, B].into_iter().map(|seat| FixturePlayer { label: format!("Player {}", seat.0), life: 40 }).collect(),
        cards: vec![fixture_card(BOLT, B, Zone::Hand), fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield)],
    }).unwrap();
    let dying = stable_object(&game, ELVES);
    let cast = command(&game, B, |action| matches!(action, Action::Cast { .. }), vec![
        choice("target_0", vec![ChoiceValue::Target { target: Target::Object { object: dying } }]),
    ]);
    game.submit(&cast).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    assert!(game.state.object(dying).is_err());
    let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
    for player in [B, A] {
        assert_eq!(pass(&mut game, player).events, pass(&mut replay, player).events);
    }
    assert_eq!(snapshot(&game), snapshot(&replay));
    let created: Vec<_> = game.state.battlefield().filter(|object| object.definition == token)
        .map(|object| object.reference()).collect();
    assert_eq!(created.len(), 3);
    for _ in 0..20 {
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
            break;
        }
        pass(&mut game, actor);
    }
    let attacker = stable_object(&game, ISAMARU);
    let attack = command(&game, B, |action| *action == Action::DeclareAttackers, vec![
        choice(&declaration_slot_id(attacker), vec![ChoiceValue::Target { target: Target::Player { seat: A } }]),
    ]);
    game.submit(&attack).unwrap();
    let offers = crate::game::combat::blocker_offers(&game.catalog, &game.state, A).unwrap();
    assert!(!offers.iter().any(|offer| created.contains(&offer.blocker)));
}

#[test]
fn additive_legendary_copy_survives_restore_without_altering_the_original() {
    let mut spell = card(BOLT, "Legendary copy", CardType::Sorcery, ManaColor::Red);
    spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    spell.abilities[0].targets = vec![TargetRequirement::Object {
        predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact, CardType::Enchantment], ..Default::default() },
    }];
    spell.abilities[0].instructions = vec![Operation::CreateTokenCopy {
        target: 0, origin: CopySpecOrigin::Target, amount: AmountExpr::Fixed(1),
        recipient: None, tapped: false, attacking: false, cleanup: None,
        copy_exception: Some(TokenCopyException { add_legendary: true, ..Default::default() }),
        temporary_keywords: vec![], keyword_duration: None,
    }];
    let mut conflicting = spell.clone();
    let Operation::CreateTokenCopy { copy_exception, .. } = &mut conflicting.abilities[0].instructions[0] else {
        unreachable!();
    };
    copy_exception.as_mut().unwrap().remove_legendary = true;
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![conflicting]).is_err());
    let mut game = v6_game(vec![spell, card(ELVES, "Artifact", CardType::Artifact, ManaColor::Green)], vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, A, Zone::Battlefield),
    ]);
    let original = stable_object(&game, ELVES);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![
        choice("target_0", vec![ChoiceValue::Target { target: Target::Object { object: original } }]),
    ]);
    game.submit(&cast).unwrap();
    let mut resumed = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for player in [A, B] {
        assert_eq!(pass(&mut game, player).events, pass(&mut resumed, player).events);
    }
    assert_eq!(snapshot(&game), snapshot(&resumed));
    let copy = game.state.battlefield().find(|object| object.reference() != original).unwrap().reference();
    assert!(current_characteristics(&game.state, &game.catalog, copy).unwrap().unwrap().legendary);
    assert!(!current_characteristics(&game.state, &game.catalog, original).unwrap().unwrap().legendary);
}
