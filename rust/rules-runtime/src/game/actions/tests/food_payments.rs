#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;

fn ordinary_food_result_token(
    card: &str,
    ability: &str,
    path: crate::game::artifacts::instruction_path::InstructionPath,
) -> crate::game::artifacts::TokenDefinition {
    let id = crate::game::artifacts::derivative_id(ability, &path).unwrap();
    let action = crate::game::artifacts::fixture_ability(
        format!("{id}:activated:0"),
        AbilityKind::Activated {
            activation: ActivationSpec {
                access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                spend_restriction: None,
                requirements: Default::default(),
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: fixed_cost(2),
                    tap_source: true,
                    untap_source: false,
                    sacrifice_source: true,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
            },
        },
        vec![],
        vec![Operation::GainLife { amount: 3 }],
    );
    crate::game::artifacts::TokenDefinition {
        id,
        parent_card: card.into(),
        parent_ability: ability.into(),
        instruction_path: (!path.children().is_empty()).then_some(path),
        definition_sha256: String::new(),
        name: "Food Token".into(),
        card_types: vec![CardType::Artifact],
        subtypes: vec!["food".into()],
        colors: vec![],
        power: None,
        toughness: None,
        keywords: vec![],
        abilities: vec![action],
        legendary: false,
    }
}

fn token_result_activation(tap_source: bool) -> AbilityKind {
    AbilityKind::Activated {
        activation: ActivationSpec {
            access: crate::game::artifacts::ActivationAccess::BattlefieldController,
            spend_restriction: None,
            requirements: Default::default(),
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: fixed_cost(0),
                tap_source,
                untap_source: false,
                sacrifice_source: false,
                exile_source: false,
                discard_source: false,
                life_payment: 0,
                loyalty_delta: None,
                crew_power: None,
                energy_payment: 0,
                selected_cost: None,
                station: None,
            },
            result: ActivationResult::Stack,
        },
    }
}

#[test]
fn paid_food_checks_committed_toughness_at_threshold_after_restore() {
    use crate::game::artifacts::fixture_catalog_v6_with_tokens;
    use crate::game::artifacts::instruction_path::InstructionPath;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef, PaidObjectCharacteristic};
    use crate::game::artifacts::selected_cost::{SelectedCost, SourceRelation};

    let source_id = "65000000-0000-0000-0000-000000000001";
    let ability_id = format!("{source_id}:ability:ab1");
    let food =
        ordinary_food_result_token(source_id, &ability_id, InstructionPath::flat(0).unwrap());
    for toughness in [3, 4, 6] {
        let mut source = card(
            source_id,
            "Paid Food witness",
            CardType::Artifact,
            ManaColor::Colorless,
        );
        let mut activation = crate::game::artifacts::fixture_ability(
            ability_id.clone(),
            token_result_activation(true),
            vec![],
            vec![Operation::CreateFoodByPaidToughness {
                token: food.id.clone(),
                amount: AmountExpr::Captured(BoundAmountRef::PaidObject {
                    slot: CostSlotId(0),
                    characteristic: PaidObjectCharacteristic::Toughness,
                }),
            }],
        );
        activation.costs = Some(CostSpec {
            objects: vec![ObjectCost::Selected {
                term: SelectedCost::sacrifice(
                    1,
                    SourceRelation::Eligible,
                    Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature],
                        ..Default::default()
                    }),
                ),
            }],
            ..Default::default()
        });
        source.abilities.push(activation);
        let mut victim = card(ELVES, "Paid creature", CardType::Creature, ManaColor::Green);
        victim.toughness = Some(toughness);
        let mut invalid = source.clone();
        invalid.abilities[1].costs = None;
        assert!(fixture_catalog_v6_with_tokens(vec![invalid], vec![food.clone()]).is_err());
        let catalog = Arc::new(
            fixture_catalog_v6_with_tokens(vec![source, victim], vec![food.clone()]).unwrap(),
        );
        let mut game = Game::from_checked_fixture(
            Arc::clone(&catalog),
            Fixture {
                game_id: format!("paid-food-{toughness}"),
                seed: 60,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B]
                    .into_iter()
                    .map(|s| FixturePlayer {
                        label: format!("Seat {}", s.0),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    fixture_card(source_id, A, Zone::Battlefield),
                    fixture_card(ELVES, A, Zone::Battlefield),
                    fixture_card(ELVES, B, Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let victim = game
            .state
            .battlefield()
            .find(|card| card.definition == ELVES && card.owner == A)
            .unwrap()
            .reference();
        let foreign = game
            .state
            .battlefield()
            .find(|card| card.definition == ELVES && card.owner == B)
            .unwrap()
            .reference();
        let pick = |action: &Action| matches!(action, Action::Activate { ability, .. } if ability == &ability_id);
        let pending = decision(&game, A);
        let offer = pending
            .offers
            .iter()
            .find(|offer| pick(&offer.action))
            .unwrap();
        let slot = offer
            .choices
            .iter()
            .find(|slot| {
                slot.options
                    .contains(&ChoiceValue::CostObject { object: victim })
            })
            .expect("one paid creature slot");
        let submit = |game: &Game, object| {
            command(
                game,
                A,
                pick,
                vec![choice(&slot.id, vec![ChoiceValue::CostObject { object }])],
            )
        };
        let old = snapshot(&game);
        let illegal = submit(&game, foreign);
        assert!(game.submit(&illegal).is_err());
        assert_eq!(snapshot(&game), old);
        let valid = submit(&game, victim);
        game.submit(&valid).unwrap();
        assert_eq!(game.state.card(victim.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(
            game.state
                .battlefield()
                .filter(|card| card.definition == food.id)
                .count(),
            0
        );
        let mut replay = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        pass(&mut replay, A);
        pass(&mut replay, B);
        assert_eq!(
            replay
                .state
                .battlefield()
                .filter(|card| card.definition == food.id)
                .count(),
            if toughness >= 4 { 2 } else { 1 }
        );
    }
}

#[test]
fn graveyard_creature_food_result_uses_the_committed_arrival() {
    use crate::game::artifacts::fixture_catalog_v6_with_tokens;
    use crate::game::artifacts::instruction_path::{
        EffectCondition, InstructionBranch, InstructionPath,
    };

    let source_id = "65000000-0000-0000-0000-000000000002";
    let ability_id = format!("{source_id}:ability:ab1");
    let food = ordinary_food_result_token(
        source_id,
        &ability_id,
        InstructionPath::flat(0)
            .unwrap()
            .child(InstructionBranch::Sequence, 1)
            .unwrap()
            .child(InstructionBranch::Then, 0)
            .unwrap(),
    );
    for kind in [CardType::Creature, CardType::Instant] {
        let mut source = card(
            source_id,
            "Exile Food witness",
            CardType::Artifact,
            ManaColor::Colorless,
        );
        source
            .abilities
            .push(crate::game::artifacts::fixture_ability(
                ability_id.clone(),
                token_result_activation(true),
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..Default::default()
                    },
                }],
                vec![Operation::Sequence {
                    body: vec![
                        Operation::Exile { target: 0 },
                        Operation::Conditional {
                            condition: EffectCondition::PriorZoneCardType {
                                slot: 0,
                                origin: Zone::Graveyard,
                                card_type: CardType::Creature,
                            },
                            then_body: vec![Operation::CreateToken {
                                token: food.id.clone(),
                                count: 1,
                                recipient: None,
                                tapped: false,
                                attacking: false,
                                cleanup: None,
                            }],
                            else_body: vec![],
                        },
                    ],
                }],
            ));
        let mut witness = card(BOLT, "Exile witness", kind, ManaColor::Red);
        if kind == CardType::Instant {
            witness.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
        }
        let catalog = Arc::new(
            fixture_catalog_v6_with_tokens(vec![source, witness], vec![food.clone()]).unwrap(),
        );
        let mut game = Game::from_checked_fixture(
            Arc::clone(&catalog),
            Fixture {
                game_id: format!("exiled-food-{kind:?}"),
                seed: 72,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B]
                    .into_iter()
                    .map(|s| FixturePlayer {
                        label: format!("Seat {}", s.0),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    fixture_card(source_id, A, Zone::Battlefield),
                    fixture_card(BOLT, B, Zone::Graveyard),
                ],
            },
        )
        .unwrap();
        let victim = stable_object(&game, BOLT);
        let cast = command(
            &game,
            A,
            |action| {
                matches!(action,
            Action::Activate { ability, .. } if ability == &ability_id)
            },
            vec![target(Target::Object { object: victim })],
        );
        game.submit(&cast).unwrap();
        let mut replay = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        pass(&mut replay, A);
        pass(&mut replay, B);
        assert_eq!(replay.state.card(victim.id).unwrap().zone, Zone::Exile);
        assert_eq!(
            replay
                .state
                .battlefield()
                .filter(|card| card.definition == food.id)
                .count(),
            if kind == CardType::Creature { 1 } else { 0 }
        );
    }
}
