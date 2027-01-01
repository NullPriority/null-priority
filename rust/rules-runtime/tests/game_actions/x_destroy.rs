use super::*;
use _np_rules_native::game::{
    actions::QuotedSlotDomain,
    artifacts::{ManaColor, Operation, action_targets::TargetCount},
    state::Snapshot,
    wire::PaymentQuoteRequest,
};

const BY_FORCE: &str = "7ce950fb-e065-45d3-aeff-f8c475460754";
const HELIOD: &str = "e7564d66-767c-4cd9-a5f0-0f2488a4a74b";
const RELEASE: &str = "3b583358-d0d5-4f53-b06c-c6439156e684";
const INFESTATION: &str = "1b704798-0c69-4c18-ac7e-42933ce90028";
const DREGS: &str = "8126e60b-cf3d-4bf0-bfb5-f1e914d3e20e";
const AVALANCHE: &str = "a349e526-882c-454f-ba79-ad17340f8153";

const LEAD_GOLEM: &str = "5810c1e2-5a36-4a87-be4e-890ba1627b46";
const SNOW_MOUNTAIN: &str = "ca9f660b-e07d-4f42-a46e-abd0ca72510c";
const MOUNTAIN: &str = "a3fb7228-e76b-4e96-a40e-20b5fed75685";
const PLAINS: &str = "bc71ebf6-2056-41f7-be35-b2e5c34afa99";
const FOREST: &str = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6";
const SWAMP: &str = "56719f6a-1a6c-4c0a-8d21-18f7d7350b68";

#[derive(Clone, Copy)]
struct Case {
    spell: &'static str,
    funding: &'static str,
    mana: ManaColor,
    fixed_generic: u32,
    fixed_colored: u32,
    x_units: u32,
    target: &'static str,
    up_to: bool,
    tokens_per_x: usize,
    draws_per_x: usize,
}

const FORCE: Case = Case {
    spell: BY_FORCE,
    funding: MOUNTAIN,
    mana: ManaColor::Red,
    fixed_generic: 0,
    fixed_colored: 1,
    x_units: 1,
    target: LEAD_GOLEM,
    up_to: false,
    tokens_per_x: 0,
    draws_per_x: 0,
};
const INTERVENTION: Case = Case {
    spell: HELIOD,
    funding: PLAINS,
    mana: ManaColor::White,
    fixed_colored: 2,
    ..FORCE
};

fn catalog() -> Arc<Catalog> {
    let pack = std::env::var_os("NP_NATIVE_GAME_PACK_V6").expect("approved X-destruction V6 pack");
    let catalog = Catalog::from_json(&std::fs::read(pack).unwrap()).unwrap();
    assert_eq!(catalog.schema_version(), 6);
    Arc::new(catalog)
}

fn play(catalog: &Arc<Catalog>, case: Case, x: u32, gain_life: bool) {
    let card = |definition: &str, owner, zone| FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let ability_id = format!("{}:spell:front", case.spell);
    for id in [case.spell, case.funding, case.target] {
        assert!(catalog.card(id).is_some(), "proof pack lacks {id}");
    }
    // Fund X=3 so there is enough mana for an otherwise impossible third target.
    let available = case.fixed_generic + case.fixed_colored + case.x_units * 3;
    let mut cards = vec![
        card(case.spell, A, Zone::Hand),
        card(case.target, B, Zone::Battlefield),
        card(case.target, B, Zone::Battlefield),
        card(case.funding, B, Zone::Battlefield),
    ];
    cards.extend((0..available).map(|_| card(case.funding, A, Zone::Battlefield)));
    cards.extend((0..2 * case.draws_per_x).map(|_| card(case.funding, A, Zone::Library)));
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: format!("real-x-destroy-{}-{x}-{gain_life}", case.spell),
            seed: 41,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer {
                    label: "Caster".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "Defender".into(),
                    life: 40,
                },
            ],
            cards,
        },
    )
    .unwrap();
    let initial = game.snapshot();
    let state = initial.state();
    let legal: Vec<_> = state
        .battlefield()
        .filter(|card| card.controller == B && card.definition == case.target)
        .map(|card| Target::Object {
            object: card.reference(),
        })
        .collect();
    let illegal = state
        .battlefield()
        .find(|card| card.controller == B && card.definition == case.funding)
        .map(|card| Target::Object {
            object: card.reference(),
        })
        .unwrap();
    assert_eq!(legal.len(), 2);
    let wanted =
        |action: &Action| matches!(action, Action::Cast { ability, .. } if ability == &ability_id);

    let ability = catalog.ability(&ability_id).unwrap();
    let destroy = |ops: &[Operation]| {
        matches!(ops.first(),
        Some(Operation::DestroyTargets { targets, announced_target_count: true, .. }) if targets.is_empty())
    };
    let mode = if case.spell == HELIOD {
        assert_eq!(ability.modes.len(), 2);
        Some(
            ability
                .modes
                .iter()
                .find(|mode| destroy(&mode.instructions) != gain_life)
                .unwrap(),
        )
    } else {
        assert!(destroy(&ability.instructions));
        assert!(ability.modes.is_empty());
        None
    };
    let local = |slot: &str| match mode {
        Some(mode) => format!("mode_{}_{slot}", mode.id.0),
        None => slot.to_owned(),
    };
    let target_slot = if gain_life {
        let mode = mode.expect("life mode");
        match mode.target_groups.as_slice() {
            [] => {
                assert_eq!(mode.targets.len(), 1);
                local("target_0")
            }
            [group] => {
                assert_eq!(group.count, TargetCount::Fixed(1));
                local(&format!("target_group_{}", group.id.0))
            }
            _ => panic!("life mode must target one player"),
        }
    } else {
        let groups = mode.map_or(ability.target_groups.as_slice(), |mode| {
            mode.target_groups.as_slice()
        });
        let [group] = groups else {
            panic!("missing announced-X group on {ability_id}")
        };
        assert_eq!(
            group.count,
            TargetCount::AnnouncedX {
                minimum: 0,
                coefficient: 1,
                up_to: case.up_to,
            }
        );
        local(&format!("target_group_{}", group.id.0))
    };
    let prefix = |number| {
        let mut choices = vec![choose("x", ChoiceValue::Number { value: number })];
        if let Some(mode) = mode {
            choices.push(choose(
                "mode",
                ChoiceValue::Option {
                    id: format!("mode_{}", mode.id.0),
                },
            ));
        }
        choices
    };
    let targets = |selected: &[Target]| ChoiceInput {
        slot: target_slot.clone(),
        values: selected
            .iter()
            .map(|target| ChoiceValue::Target { target: *target })
            .collect(),
    };

    let declaration = command(&game, A, wanted, prefix(x));
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| offer.id == declaration.offer_id)
        .unwrap();
    assert_eq!(
        offer.choices.iter().filter(|slot| slot.id == "x").count(),
        1
    );
    assert!(
        offer
            .choices
            .iter()
            .all(|slot| slot.id != local("x") || slot.id == "x")
    );
    let quote = game
        .quote_payment(
            Viewer::Seat(A),
            &PaymentQuoteRequest {
                expected_revision: declaration.expected_revision,
                decision_id: declaration.decision_id,
                offer_id: declaration.offer_id,
                prefix: declaration.selection.clone(),
            },
        )
        .unwrap();
    if !gain_life {
        let domain = quote
            .updates
            .iter()
            .find(|update| update.slot == target_slot)
            .unwrap();
        let QuotedSlotDomain::Constrained { min, max, options } = &domain.domain else {
            panic!("target group must be constrained by X")
        };
        assert_eq!(u32::from(*min), if case.up_to { 0 } else { x });
        assert_eq!(u32::from(*max), x);
        if x != 0 {
            assert!(
                legal
                    .iter()
                    .all(|target| options.contains(&ChoiceValue::Target { target: *target }))
            );
            assert!(!options.contains(&ChoiceValue::Target { target: illegal }));
        }
    }

    let selected = if gain_life {
        vec![Target::Player { seat: B }]
    } else {
        legal[..usize::try_from(if case.up_to { x.min(1) } else { x }).unwrap()].to_vec()
    };
    let mut choices = prefix(x);
    if !selected.is_empty() {
        choices.push(targets(&selected));
    }
    let cast = command(&game, A, wanted, choices);
    let priced = game
        .quote_payment(
            Viewer::Seat(A),
            &PaymentQuoteRequest {
                expected_revision: cast.expected_revision,
                decision_id: cast.decision_id,
                offer_id: cast.offer_id,
                prefix: cast.selection.clone(),
            },
        )
        .unwrap();
    assert!(priced.can_finish);
    assert_eq!(
        priced.price.unwrap().generic,
        u64::from(case.fixed_generic + case.x_units * x)
    );

    let mut reject = |choices| {
        let forged = command(&game, A, wanted, choices);
        assert_eq!(
            game.submit(&forged).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(game.snapshot(), initial);
    };
    if !gain_life && x == 2 {
        let mut bad = prefix(x);
        bad.push(targets(&[legal[0], illegal]));
        reject(bad);
        if !case.up_to {
            let mut too_few = prefix(3);
            too_few.push(targets(&legal));
            reject(too_few);
        }
    }
    if mode.is_some() {
        let mut override_x = cast.selection.choices.clone();
        override_x.push(choose(&local("x"), ChoiceValue::Number { value: 1 }));
        reject(override_x);
    }

    let mut journal = Vec::new();
    let mut expected_spend = [0; 6];
    expected_spend[case.mana.index()] = case.fixed_generic + case.fixed_colored + case.x_units * x;
    let events = apply(&mut game, &mut journal, cast);
    assert!(
        events
            .iter()
            .any(|event| matches!(event, EventKind::SpellCast {
        seat, ability, targets, spent, announced_x: Some(announced), ..
    } if *seat == A && ability == &ability_id && *targets == selected
        && *spent == expected_spend && *announced == x))
    );
    let held = game.snapshot();
    let [item] = stack(held.state()) else {
        panic!("expected the real spell on the stack")
    };
    let receipt = item.paid_cost.as_ref().unwrap();
    assert_eq!(receipt.declaration.announced_x, Some(x));
    assert_eq!(receipt.declaration.announced_y, None);
    assert_eq!(receipt.declaration.mode, mode.map(|mode| mode.id));
    assert!(receipt.declaration.declared_modes.is_empty());
    if !gain_life {
        assert_eq!(receipt.declaration.target_groups.len(), 1);
        assert_eq!(
            usize::from(receipt.declaration.target_groups[0].count),
            selected.len()
        );
    }
    assert_eq!(receipt.mana_spent, expected_spend);
    assert_eq!(item.object.targets, selected);

    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    let resolved = game.snapshot();
    let state = resolved.state();
    assert!(stack(state).is_empty());
    for target in legal {
        let Target::Object { object } = target else {
            unreachable!()
        };
        assert_eq!(
            state.card(object.id).unwrap().zone,
            if selected.contains(&target) {
                Zone::Graveyard
            } else {
                Zone::Battlefield
            }
        );
    }
    assert_eq!(
        state.player(B).unwrap().life,
        40 + if gain_life {
            2 * i32::try_from(x).unwrap()
        } else {
            0
        }
    );
    assert_eq!(
        state
            .battlefield()
            .filter(|card| card.controller == A && card.physical.is_none())
            .count(),
        case.tokens_per_x * x as usize
    );
    assert_eq!(
        state.objects_in(A, Zone::Hand).len(),
        case.draws_per_x * x as usize
    );
    let wire = serde_json::to_vec(&held).unwrap();
    let decoded: Snapshot = serde_json::from_slice(&wire).unwrap();
    let mut resumed = Game::restore(catalog.clone(), decoded).unwrap();
    for command in &journal[1..] {
        resumed.submit(command).unwrap();
    }
    let mut replayed = Game::restore(catalog.clone(), initial).unwrap();
    for command in &journal {
        replayed.submit(command).unwrap();
    }
    assert_eq!(resumed.snapshot(), resolved);
    assert_eq!(replayed.snapshot(), resolved);
}

#[test]
#[ignore = "requires NP_NATIVE_GAME_PACK_V6 with By Force, Lead Golem and Mountain"]
fn by_force_uses_its_paid_x_for_exact_destruction_and_replays() {
    let catalog = catalog();
    for x in [0, 2] {
        play(&catalog, FORCE, x, false);
    }
}

#[test]
#[ignore = "requires NP_NATIVE_GAME_PACK_V6 with Heliod's Intervention, Lead Golem and Plains"]
fn heliods_intervention_uses_one_paid_x_across_modes_and_replays() {
    let catalog = catalog();
    for x in [0, 2] {
        play(&catalog, INTERVENTION, x, false);
        play(&catalog, INTERVENTION, x, true);
    }
}

#[test]
#[ignore = "requires NP_NATIVE_GAME_PACK_V6 with Release the Gremlins, Pest Infestation and Dregs of Sorrow"]
fn x_destruction_retains_its_followups_and_target_quality() {
    let catalog = catalog();
    let cases = [
        Case {
            spell: RELEASE,
            x_units: 2,
            tokens_per_x: 1,
            ..FORCE
        },
        Case {
            spell: INFESTATION,
            funding: FOREST,
            mana: ManaColor::Green,
            x_units: 2,
            up_to: true,
            tokens_per_x: 2,
            ..FORCE
        },
        Case {
            spell: DREGS,
            funding: SWAMP,
            mana: ManaColor::Black,
            fixed_generic: 4,
            draws_per_x: 1,
            ..FORCE
        },
    ];
    for case in cases {
        play(&catalog, case, 2, false);
    }
}

#[test]
#[ignore = "requires NP_NATIVE_GAME_PACK_V6 with Avalanche, Snow-Covered Mountain and Mountain"]
fn avalanche_uses_paid_x_and_requires_snow_targets() {
    let catalog = catalog();
    play(
        &catalog,
        Case {
            spell: AVALANCHE,
            fixed_generic: 2,
            fixed_colored: 2,
            target: SNOW_MOUNTAIN,
            ..FORCE
        },
        2,
        false,
    );
}
