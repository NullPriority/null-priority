use super::*;
use crate::game::Game;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardProvenance, ManaColor, ManaCost, Operation,
    TargetRequirement, fixture_catalog,
};
use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Snapshot};
use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Target, Viewer};
use std::sync::Arc;

// Pinned Oracle records supply the independently expected fixed characteristics.
const ANTHEM: &str = "e3886fe8-9b76-4613-8891-4ec74657c087";
const BEARS: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";
const DRAKE: &str = "d6ffdaf0-ac08-4de9-bbce-2eab2f86bcca";
const GROWTH: &str = "5748ebf1-24e3-499d-ab7c-c2cebd462a24";
const FOREST: &str = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6";
const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn card(
    id: &str,
    name: &str,
    card_type: CardType,
    color: ManaColor,
    generic: u16,
    colored: u16,
) -> CardDefinition {
    let mut cost = [0; 6];
    cost[color.index()] = colored;
    CardDefinition {
        id: id.into(),
        name: name.into(),
        card_types: vec![card_type],
        legendary: false,
        basic: false,
        token: false,
        subtypes: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        color_identity: vec![color],
        mana_cost: Some(ManaCost {
            generic,
            colored: cost,
        }),
        abilities: vec![AbilityDefinition {
            id: format!("{id}:fixture:spell"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
        }],
        static_modifiers: Vec::new(),
        source: CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        },
    }
}

fn witness_catalog() -> Catalog {
    let mut anthem = card(
        ANTHEM,
        "Glorious Anthem",
        CardType::Enchantment,
        ManaColor::White,
        1,
        2,
    );
    anthem.abilities.push(AbilityDefinition {
        id: format!("{ANTHEM}:fixture:static"),
        kind: AbilityKind::Static,
        targets: Vec::new(),
        instructions: Vec::new(),
    });
    anthem.static_modifiers.push(StaticModifier {
        selector: RecipientSelector::ControlledCreatures,
        modifier: Modifier {
            power: 1,
            toughness: 1,
            keywords: Vec::new(),
        },
    });
    let mut bears = card(
        BEARS,
        "Grizzly Bears",
        CardType::Creature,
        ManaColor::Green,
        1,
        1,
    );
    bears.subtypes = vec!["Bear".into()];
    bears.power = Some(2);
    bears.toughness = Some(2);
    let mut drake = card(
        DRAKE,
        "Wind Drake",
        CardType::Creature,
        ManaColor::Blue,
        2,
        1,
    );
    drake.subtypes = vec!["Drake".into()];
    drake.power = Some(2);
    drake.toughness = Some(2);
    drake.keywords = vec![Keyword::Flying];
    let mut growth = card(
        GROWTH,
        "Giant Growth",
        CardType::Instant,
        ManaColor::Green,
        0,
        1,
    );
    let growth_spell = &mut growth.abilities[0];
    growth_spell.targets = vec![TargetRequirement::Creature];
    growth_spell.instructions = vec![Operation::TargetedTemporaryModifier {
        target: 0,
        power: 3,
        toughness: 3,
        keywords: Vec::new(),
    }];
    let mut forest = card(FOREST, "Forest", CardType::Land, ManaColor::Green, 0, 0);
    forest.basic = true;
    forest.subtypes = vec!["Forest".into()];
    forest.mana_cost = None;
    forest.abilities[0] = AbilityDefinition {
        id: format!("{FOREST}:fixture:mana"),
        kind: AbilityKind::Mana {
            output: ManaColor::Green,
        },
        targets: Vec::new(),
        instructions: Vec::new(),
    };
    fixture_catalog(vec![anthem, bears, drake, growth, forest]).unwrap()
}

fn fixture() -> Fixture {
    Fixture {
        game_id: "layer-witness".into(),
        seed: 7,
        first_player: A,
        config: GameConfig::default(),
        players: ["A", "B"]
            .into_iter()
            .map(|label| FixturePlayer {
                label: label.into(),
                life: 40,
            })
            .collect(),
        cards: [
            (ANTHEM, A, Zone::Battlefield),
            (BEARS, A, Zone::Battlefield),
            (DRAKE, B, Zone::Battlefield),
            (FOREST, A, Zone::Battlefield),
            (FOREST, B, Zone::Library),
            (GROWTH, A, Zone::Hand),
        ]
        .into_iter()
        .map(|(definition, owner, zone)| FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        })
        .collect(),
    }
}

fn setup() -> (Catalog, State) {
    let catalog = witness_catalog();
    let state = State::from_fixture(&catalog, fixture()).unwrap();
    (catalog, state)
}

fn permanent(state: &State, definition: &str) -> ObjectRef {
    state
        .battlefield()
        .find(|card| card.definition == definition)
        .unwrap()
        .reference()
}

fn stats(state: &State, catalog: &Catalog, target: ObjectRef) -> (i32, i32) {
    let current = effective_creature(state, catalog, target).unwrap().unwrap();
    (current.power, current.toughness)
}

fn growth(catalog: &Catalog) -> Modifier {
    let definition = catalog.card(GROWTH).unwrap();
    let Operation::TargetedTemporaryModifier {
        power,
        toughness,
        keywords,
        ..
    } = &definition.spell_ability().unwrap().instructions[0]
    else {
        panic!("Giant Growth witness has the wrong operation")
    };
    Modifier {
        power: *power,
        toughness: *toughness,
        keywords: keywords.clone(),
    }
}

#[test]
fn anthem_and_counters_follow_live_control_and_source_presence() {
    let (catalog, mut state) = setup();
    let anthem = permanent(&state, ANTHEM);
    let bears = permanent(&state, BEARS);
    let drake = permanent(&state, DRAKE);
    assert_eq!(stats(&state, &catalog, bears), (3, 3));
    assert_eq!(stats(&state, &catalog, drake), (2, 2));
    assert_eq!(effective_creature(&state, &catalog, anthem).unwrap(), None);
    assert!(
        effective_creature(&state, &catalog, drake)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Flying)
    );

    state.add_counters(bears, "+1/+1", 1).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (4, 4));
    state.change_control(anthem, B).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (3, 3));
    assert_eq!(stats(&state, &catalog, drake), (3, 3));

    state.move_object(anthem, Zone::Graveyard, None).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (3, 3));
    assert_eq!(stats(&state, &catalog, drake), (2, 2));
}

#[test]
fn giant_growth_locks_only_the_resolving_incarnation_and_expires_in_cleanup() {
    let (catalog, mut state) = setup();
    let bears = permanent(&state, BEARS);
    let drake = permanent(&state, DRAKE);
    add_until_end_of_turn(&mut state, &catalog, bears, growth(&catalog)).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (6, 6));
    assert_eq!(stats(&state, &catalog, drake), (2, 2));
    state.change_control(bears, B).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (5, 5));

    let checkpoint = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
    let mut restored = serde_json::from_slice::<Snapshot>(&checkpoint)
        .unwrap()
        .restore(&catalog)
        .unwrap();
    assert_eq!(stats(&restored, &catalog, bears), (5, 5));
    expire_end_of_turn(&mut restored);
    expire_end_of_turn(&mut restored);
    assert_eq!(stats(&restored, &catalog, bears), (2, 2));

    state.move_object(bears, Zone::Exile, None).unwrap();
    let exiled = state.card(bears.id).unwrap().reference();
    state
        .move_object(exiled, Zone::Battlefield, Some(A))
        .unwrap();
    let returned = state.card(bears.id).unwrap().reference();
    assert_ne!(returned, bears);
    assert_eq!(effective_creature(&state, &catalog, bears).unwrap(), None);
    assert_eq!(stats(&state, &catalog, returned), (3, 3));
    assert!(validate_journal(&state).is_ok());
    assert_eq!(
        add_until_end_of_turn(&mut state, &catalog, bears, growth(&catalog))
            .unwrap_err()
            .code,
        ErrorCode::IllegalAction
    );
}

#[test]
fn temporary_keywords_and_invalid_journal_shapes_are_checked() {
    let (catalog, mut state) = setup();
    let drake = permanent(&state, DRAKE);
    let grant = Modifier {
        power: 0,
        toughness: 0,
        keywords: vec![Keyword::Flying, Keyword::Haste],
    };
    add_until_end_of_turn(&mut state, &catalog, drake, grant).unwrap();
    let current = effective_creature(&state, &catalog, drake)
        .unwrap()
        .unwrap();
    assert_eq!(current.keywords, vec![Keyword::Flying, Keyword::Haste]);
    expire_end_of_turn(&mut state);
    assert_eq!(
        effective_creature(&state, &catalog, drake)
            .unwrap()
            .unwrap()
            .keywords,
        vec![Keyword::Flying]
    );

    let overflow = Modifier {
        power: i32::MAX,
        toughness: 0,
        keywords: Vec::new(),
    };
    assert_eq!(
        add_until_end_of_turn(&mut state, &catalog, drake, overflow)
            .unwrap_err()
            .code,
        ErrorCode::InvalidState
    );
    assert!(state.continuous_effects.is_empty());

    let future = ObjectRef {
        id: drake.id,
        incarnation: drake.incarnation + 1,
    };
    let applied_turn = state.turn_sequence();
    state.continuous_effects.push(TimedModifier {
        target: future,
        duration: Duration::UntilEndOfTurn,
        applied_turn,
        modifier: growth(&catalog),
    });
    assert_eq!(
        validate_journal(&state).unwrap_err().code,
        ErrorCode::InvalidState
    );
}

fn submit_offer(game: &mut Game, action: Action, selection: Selection) {
    let pilot = game.decision_owner().unwrap();
    let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| offer.action == action)
        .unwrap_or_else(|| panic!("expected {action:?} in {:?}", decision.offers));
    game.submit(&Command {
        pilot,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection,
    })
    .unwrap();
}

fn play_growth_and_cleanup(catalog: Catalog) {
    let mana_ability = catalog
        .card(FOREST)
        .unwrap()
        .abilities
        .iter()
        .find(|ability| {
            matches!(
                ability.kind,
                AbilityKind::Mana {
                    output: ManaColor::Green
                }
            )
        })
        .unwrap()
        .id
        .clone();
    let growth_ability = catalog
        .card(GROWTH)
        .unwrap()
        .spell_ability()
        .unwrap()
        .id
        .clone();
    let mut game = Game::from_checked_fixture(Arc::new(catalog), fixture()).unwrap();
    let start = game.snapshot();
    let bears = permanent(start.state(), BEARS);
    let forest = permanent(start.state(), FOREST);
    let spell = start
        .state()
        .cards()
        .find(|card| card.definition == GROWTH)
        .unwrap()
        .reference();
    let observed_bears = |game: &Game| {
        let view = game.observe(Viewer::Spectator).unwrap();
        let card = view.visible_card(bears).unwrap();
        (card.power, card.toughness)
    };
    assert_eq!(observed_bears(&game), (Some(3), Some(3)));
    assert_eq!(game.decision_owner(), Some(A));

    submit_offer(
        &mut game,
        Action::Activate {
            source: forest,
            ability: mana_ability,
        },
        Selection::default(),
    );
    submit_offer(
        &mut game,
        Action::Cast {
            source: spell,
            ability: growth_ability,
        },
        Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: bears },
                }],
            }],
        },
    );
    assert_eq!(observed_bears(&game), (Some(3), Some(3)));
    submit_offer(&mut game, Action::Pass, Selection::default());
    assert_eq!(game.decision_owner(), Some(B));
    assert_eq!(observed_bears(&game), (Some(3), Some(3)));
    submit_offer(&mut game, Action::Pass, Selection::default());
    assert_eq!(observed_bears(&game), (Some(6), Some(6)));
    assert_eq!(
        game.snapshot().state().card(spell.id).unwrap().zone,
        Zone::Graveyard
    );

    let first_turn = start.state().turn_sequence();
    for _ in 0..32 {
        if game.snapshot().state().turn_sequence() != first_turn {
            break;
        }
        let pilot = game.decision_owner().unwrap();
        let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
        let action = if decision
            .offers
            .iter()
            .any(|offer| offer.action == Action::Pass)
        {
            Action::Pass
        } else {
            Action::DeclareAttackers
        };
        submit_offer(&mut game, action, Selection::default());
    }
    assert_eq!(game.snapshot().state().turn_sequence(), first_turn + 1);
    assert_eq!(observed_bears(&game), (Some(3), Some(3)));
}

#[test]
fn giant_growth_updates_actual_match_observation_only_after_resolution() {
    play_growth_and_cleanup(witness_catalog());
}

#[test]
#[ignore = "requires the frozen real M1 card artifact in NP_NATIVE_CERT_PACK"]
fn native_real_anthem_and_giant_growth_resolve_and_cleanup() {
    let path = std::env::var_os("NP_NATIVE_CERT_PACK")
        .expect("set NP_NATIVE_CERT_PACK to the frozen M1 bundle");
    let bytes = std::fs::read(path).expect("read the frozen M1 bundle");
    play_growth_and_cleanup(Catalog::from_json(&bytes).expect("load the frozen M1 bundle"));
}
