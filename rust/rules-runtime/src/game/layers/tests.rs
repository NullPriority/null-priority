use super::*;
use crate::game::Game;
use crate::game::artifacts::continuous::{QualifiedContinuousModifier, RecipientBinding};
use crate::game::artifacts::quantity::{
    ConditionSubject, DefinedStat, EffectiveStat, PublicCondition, QueryDomain, QueryQuantity,
    QueryReduction,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
    ActivationSpec, ActivationTiming, CardProvenance, CardType, ContinuousModifier,
    ControllerRelation, ManaColor, ManaCost, ManaOutput, ObjectPredicate, Operation, PowerBound,
    TargetRequirement, fixture_catalog,
};
use crate::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Snapshot, State, Zone,
};
use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Target, Viewer};
use std::sync::Arc;

// Pinned Oracle records supply the independently expected fixed characteristics.
const ANTHEM: &str = "e3886fe8-9b76-4613-8891-4ec74657c087";
const BEARS: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";
const DRAKE: &str = "d6ffdaf0-ac08-4de9-bbce-2eab2f86bcca";
const GROWTH: &str = "5748ebf1-24e3-499d-ab7c-c2cebd462a24";
const FOREST: &str = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6";
const COURSER: &str = "e876d1fc-3acd-41a3-a34b-2bfa83204393";
const BALOTH: &str = "3191c6ca-4d25-4ba3-bfe1-4aeab1295573";
const BONESPLITTER: &str = "452e3f5f-ce17-4682-966b-5cc100210aee";
const ADELINE: &str = "38515f89-348b-4cf3-b7bd-1f6fe4ce2fba";
const SKYHUNTER: &str = "1e9ebdf3-306a-48e1-8096-6a1d289e108c";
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
        colors: if card_type == CardType::Land || color == ManaColor::Colorless {
            Vec::new()
        } else {
            vec![color]
        },
        color_identity: if color == ManaColor::Colorless {
            Vec::new()
        } else {
            vec![color]
        },
        mana_cost: Some(ManaCost {
            generic,
            colored: cost,
        }),
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{id}:fixture:spell"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
        }],
        source: CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        },
    }
}

fn witness_cards() -> Vec<CardDefinition> {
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
        kind: AbilityKind::Continuous {
            modifier: StaticModifier {
                selector: RecipientSelector::ControlledCreatures,
                modifier: Modifier {
                    power: 1,
                    toughness: 1,
                    keywords: Vec::new(),
                },
            }
            .into(),
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
    });
    let mut bears = card(
        BEARS,
        "Grizzly Bears",
        CardType::Creature,
        ManaColor::Green,
        1,
        1,
    );
    bears.subtypes = vec!["bear".into()];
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
    drake.subtypes = vec!["drake".into()];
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
    growth_spell.instructions = vec![Operation::ModifyTarget {
        target: 0,
        modifier: Modifier {
            power: 3,
            toughness: 3,
            keywords: Vec::new(),
        },
        condition: None,
    }];
    let mut forest = card(FOREST, "Forest", CardType::Land, ManaColor::Green, 0, 0);
    forest.basic = true;
    forest.subtypes = vec!["forest".into()];
    forest.mana_cost = None;
    forest.abilities[0] = AbilityDefinition {
        id: format!("{FOREST}:fixture:mana"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec::from_v1(ManaColor::Green),
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
    };
    vec![anthem, bears, drake, growth, forest]
}

fn witness_catalog() -> Catalog {
    fixture_catalog(witness_cards()).unwrap()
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
    let Operation::ModifyTarget { modifier, .. } =
        &definition.spell_ability().unwrap().instructions[0]
    else {
        panic!("Giant Growth witness has the wrong operation")
    };
    modifier.clone()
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
fn characteristic_batch_reads_exactly_one_immutable_board() {
    let (catalog, mut state) = setup();
    let anthem = permanent(&state, ANTHEM);
    let bears = permanent(&state, BEARS);
    let drake = permanent(&state, DRAKE);
    let sibling = state.clone();
    {
        let read = CharacteristicRead::new(&state, &catalog);
        let original_bears = read.current(bears).unwrap().unwrap();
        assert_eq!(
            (original_bears.power, original_bears.toughness),
            (Some(3), Some(3))
        );
        assert_eq!(read.current(drake).unwrap().unwrap().power, Some(2));
        assert_eq!(read.current(bears).unwrap(), Some(original_bears));
    }

    state.change_control(anthem, B).unwrap();
    assert_eq!(state.revision(), sibling.revision());
    let current = CharacteristicRead::new(&state, &catalog);
    let old = CharacteristicRead::new(&sibling, &catalog);
    assert_eq!(current.current(bears).unwrap().unwrap().power, Some(2));
    assert_eq!(old.current(bears).unwrap().unwrap().power, Some(3));
    assert_eq!(current.current(drake).unwrap().unwrap().power, Some(3));
    assert_eq!(old.current(drake).unwrap().unwrap().power, Some(2));
}

#[test]
fn characteristic_batch_preserves_nonbattlefield_and_early_guards() {
    let (catalog, mut state) = setup();
    let anthem = permanent(&state, ANTHEM);
    let bears = permanent(&state, BEARS);
    let drake = permanent(&state, DRAKE);
    let forest = permanent(&state, FOREST);
    let departed = state.move_object(bears, Zone::Graveyard, None).unwrap();
    state.object_mut(drake).unwrap().phased_out = true;
    state.object_mut(forest).unwrap().face_down = true;
    state.object_mut(anthem).unwrap().definition = "missing static source definition".into();

    let read = CharacteristicRead::new(&state, &catalog);
    assert_eq!(read.current(bears).unwrap(), None);
    assert_eq!(read.current(drake).unwrap(), None);
    assert_eq!(
        read.current(forest).unwrap_err().code,
        ErrorCode::UnsupportedCapability
    );
    let printed = read.current(departed).unwrap().unwrap();
    assert_eq!((printed.zone, printed.power), (Zone::Graveyard, Some(2)));
    assert_eq!(
        read.current(anthem).unwrap_err().code,
        ErrorCode::InvalidState
    );
}

#[cfg(feature = "native-profile")]
#[test]
fn characteristic_batch_profiles_one_lazy_static_source_collection() {
    let (catalog, state) = setup();
    let bears = permanent(&state, BEARS);
    let drake = permanent(&state, DRAKE);
    let hand = state
        .cards()
        .find(|card| card.zone == Zone::Hand)
        .unwrap()
        .reference();
    let stale = ObjectRef {
        incarnation: hand.incarnation + 1,
        ..hand
    };
    let read = CharacteristicRead::new(&state, &catalog);
    let (_, early) = crate::game::profile::capture(|| {
        assert_eq!(read.current(hand).unwrap().unwrap().zone, Zone::Hand);
        assert_eq!(read.current(stale).unwrap(), None);
    })
    .unwrap();
    let (_, battlefield) = crate::game::profile::capture(|| {
        for target in [bears, drake, bears] {
            assert!(read.current(target).unwrap().is_some());
        }
    })
    .unwrap();
    let calls = |profile: &crate::game::profile::Profile, path: &[&str]| {
        assert_eq!(profile.omitted_spans, 0);
        profile
            .paths
            .iter()
            .find(|row| row.scopes.as_slice() == path)
            .map_or(0, |row| row.calls)
    };
    let read_scope = "layers.current_characteristics";
    let collect_scope = [read_scope, "layers.static_sources"];
    assert_eq!(calls(&early, &[read_scope]), 2);
    assert_eq!(calls(&early, &collect_scope), 0);
    assert_eq!(calls(&battlefield, &[read_scope]), 3);
    assert_eq!(calls(&battlefield, &collect_scope), 1);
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

#[test]
fn timed_modifier_wire_rejects_unsupported_protection_grant() {
    let (catalog, state) = setup();
    let entry = TimedModifier {
        target: permanent(&state, BEARS),
        duration: Duration::UntilEndOfTurn,
        applied_turn: state.turn_sequence(),
        modifier: growth(&catalog),
    };
    let mut unsupported = serde_json::to_value(entry).unwrap();
    unsupported["protection"] = serde_json::json!([{"kind": "creature"}]);
    let error = serde_json::from_value::<TimedModifier>(unsupported).unwrap_err();
    assert!(error.to_string().contains("unknown field `protection`"));
}

fn set_fixture() -> (Catalog, State) {
    let mut cards = witness_cards();
    let mut courser = card(
        COURSER,
        "Nessian Courser",
        CardType::Creature,
        ManaColor::Green,
        2,
        1,
    );
    courser.subtypes = vec!["centaur".into(), "warrior".into()];
    courser.power = Some(3);
    courser.toughness = Some(3);
    let mut baloth = card(
        BALOTH,
        "Rumbling Baloth",
        CardType::Creature,
        ManaColor::Green,
        2,
        2,
    );
    baloth.subtypes = vec!["beast".into()];
    baloth.power = Some(4);
    baloth.toughness = Some(4);
    let mut blade = card(
        BONESPLITTER,
        "Bonesplitter",
        CardType::Artifact,
        ManaColor::Colorless,
        1,
        0,
    );
    blade.subtypes = vec!["equipment".into()];
    let creature = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    blade.abilities.extend([
        AbilityDefinition {
            id: format!("{BONESPLITTER}:fixture:static"),
            kind: AbilityKind::Continuous {
                modifier: ContinuousModifier {
                    recipients: RecipientBinding::AttachedObject {
                        predicate: creature.clone(),
                    },
                    modifier: Modifier {
                        power: 2,
                        toughness: 0,
                        keywords: Vec::new(),
                    },
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
        },
        AbilityDefinition {
            id: format!("{BONESPLITTER}:fixture:equip"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Sorcery,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 1,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        sacrifice_source: false,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                },
            },
            targets: vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    controller: ControllerRelation::ContextController,
                    ..creature
                },
            }],
            instructions: vec![Operation::AttachSource { target: 0 }],
            costs: None,
            modes: Vec::new(),
        },
    ]);
    let mut cub = card(
        SKYHUNTER,
        "Skyhunter Cub",
        CardType::Creature,
        ManaColor::White,
        2,
        1,
    );
    cub.subtypes = vec!["cat".into(), "knight".into()];
    cub.power = Some(2);
    cub.toughness = Some(2);
    cub.abilities.push(AbilityDefinition {
        id: format!("{SKYHUNTER}:fixture:equipped"),
        kind: AbilityKind::QualifiedContinuous {
            modifier: QualifiedContinuousModifier {
                base: ContinuousModifier {
                    recipients: RecipientBinding::SourceObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                    modifier: Modifier {
                        power: 1,
                        toughness: 1,
                        keywords: vec![Keyword::Flying],
                    },
                },
                condition: Some(PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: equipment_count(),
                    minimum: 1,
                }),
                quantity: None,
                protection: Vec::new(),
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
    });
    cards.extend([courser, baloth, blade, cub]);
    let catalog = fixture_catalog(cards).unwrap();
    let mut fixture = fixture();
    fixture.cards.extend(
        [
            (COURSER, Zone::Hand),
            (BALOTH, Zone::Hand),
            (BONESPLITTER, Zone::Battlefield),
            (SKYHUNTER, Zone::Battlefield),
        ]
        .map(|(definition, zone)| FixtureCard {
            definition: definition.into(),
            owner: A,
            controller: A,
            zone,
            tapped: false,
            commander: false,
        }),
    );
    let state = State::from_fixture(&catalog, fixture).unwrap();
    (catalog, state)
}

#[test]
fn prospective_spell_and_locked_recipients_read_their_own_stage() {
    let (catalog, mut state) = set_fixture();
    let bears = permanent(&state, BEARS);
    let drake = permanent(&state, DRAKE);
    let blade = permanent(&state, BONESPLITTER);
    let context = MatchContext {
        controller: A,
        source: Some(bears),
    };
    let threshold = ObjectPredicate {
        zones: vec![Zone::Stack],
        types_all: vec![CardType::Creature],
        controller: ControllerRelation::ContextController,
        power: Some(PowerBound::AtLeast(4)),
        ..ObjectPredicate::default()
    };
    let hand_ref = |def: &str| {
        state
            .cards()
            .find(|card| card.definition == def)
            .unwrap()
            .reference()
    };
    let courser = hand_ref(COURSER);
    let baloth = hand_ref(BALOTH);
    for (source, expected) in [(courser, false), (baloth, true)] {
        let facts = casting_characteristics(
            &state,
            &catalog,
            CastingSubject {
                source,
                actor: A,
                origin: Zone::Hand,
            },
        )
        .unwrap();
        assert_eq!(matches(&facts, &threshold, context), expected);
        assert_eq!(state.object(source).unwrap().zone, Zone::Hand);
    }

    state.attach_to_object(blade, bears).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (5, 3));
    let recipients = select_battlefield(
        &state,
        &catalog,
        &ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..threshold
        },
        context,
    )
    .unwrap();
    assert_eq!(recipients, vec![bears]);
    add_until_end_of_turn_set(
        &mut state,
        &catalog,
        &recipients,
        Modifier {
            power: 1,
            toughness: 1,
            keywords: vec![Keyword::Trample],
        },
    )
    .unwrap();
    state.change_control(drake, A).unwrap();
    state.attach_to_object(blade, drake).unwrap();
    let new_courser = state
        .move_object(courser, Zone::Battlefield, Some(A))
        .unwrap();

    let original = effective_creature(&state, &catalog, bears)
        .unwrap()
        .unwrap();
    assert_eq!((original.power, original.toughness), (4, 4));
    assert!(original.has_keyword(Keyword::Trample));
    assert_eq!(stats(&state, &catalog, drake), (5, 3));
    assert_eq!(stats(&state, &catalog, new_courser), (4, 4));
    for target in [drake, new_courser] {
        assert!(
            !effective_creature(&state, &catalog, target)
                .unwrap()
                .unwrap()
                .has_keyword(Keyword::Trample)
        );
    }

    let exiled = state.move_object(bears, Zone::Exile, None).unwrap();
    assert_eq!(prune_stale_modifiers(&mut state), 1);
    let returned = state
        .move_object(exiled, Zone::Battlefield, Some(A))
        .unwrap();
    assert_eq!(stats(&state, &catalog, returned), (3, 3));
}

#[test]
fn noncreature_keyword_grants_match_without_claiming_colors_or_stats() {
    let (catalog, mut state) = setup();
    let land = permanent(&state, FOREST);
    let bears = permanent(&state, BEARS);
    let before = state.continuous_effects.len();
    assert_eq!(
        add_until_end_of_turn_set(&mut state, &catalog, &[bears, land], growth(&catalog))
            .unwrap_err()
            .code,
        ErrorCode::IllegalAction
    );
    assert_eq!(state.continuous_effects.len(), before);

    add_until_end_of_turn(
        &mut state,
        &catalog,
        land,
        Modifier {
            power: 0,
            toughness: 0,
            keywords: vec![Keyword::Hexproof, Keyword::Indestructible],
        },
    )
    .unwrap();
    let land_facts = current_characteristics(&state, &catalog, land)
        .unwrap()
        .unwrap();
    assert!(land_facts.has_keyword(Keyword::Hexproof));
    assert!(land_facts.has_keyword(Keyword::Indestructible));
    assert_eq!((land_facts.power, land_facts.toughness), (None, None));
    assert!(!matches(
        &land_facts,
        &ObjectPredicate {
            zones: vec![Zone::Battlefield],
            colors_all: vec![ManaColor::Green],
            ..ObjectPredicate::default()
        },
        MatchContext {
            controller: A,
            source: None
        }
    ));
    expire_end_of_turn(&mut state);
    assert!(
        current_characteristics(&state, &catalog, land)
            .unwrap()
            .unwrap()
            .keywords
            .is_empty()
    );
}

#[test]
fn static_additive_recipient_cannot_read_its_own_power_stage() {
    let modifier = ContinuousModifier {
        recipients: RecipientBinding::Battlefield {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                power: Some(PowerBound::AtLeast(4)),
                ..ObjectPredicate::default()
            },
        },
        modifier: Modifier {
            power: 1,
            toughness: 1,
            keywords: Vec::new(),
        },
    };
    assert_eq!(
        modifier.validate().unwrap_err().code,
        ErrorCode::UnsupportedCapability
    );
}

#[test]
fn defined_power_reads_early_creature_count_and_adds_later_modifiers() {
    let mut cards = witness_cards();
    let mut adeline = card(
        ADELINE,
        "Adeline, Resplendent Cathar",
        CardType::Creature,
        ManaColor::White,
        1,
        2,
    );
    adeline.legendary = true;
    adeline.subtypes = vec!["human".into(), "knight".into()];
    adeline.toughness = Some(4);
    adeline.keywords = vec![Keyword::Vigilance];
    let creature = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        controller: ControllerRelation::ContextController,
        ..ObjectPredicate::default()
    };
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: creature,
        reduction: QueryReduction::Count,
    };
    adeline.abilities.push(AbilityDefinition {
        id: format!("{ADELINE}:fixture:definition"),
        kind: AbilityKind::StatDefinition {
            definition: DefinedStat {
                characteristic: EffectiveStat::Power,
                quantity: quantity.clone(),
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
    });
    cards.push(adeline);
    let catalog = fixture_catalog(cards).unwrap();
    let mut game_fixture = fixture();
    game_fixture.cards.push(FixtureCard {
        definition: ADELINE.into(),
        owner: A,
        controller: A,
        zone: Zone::Hand,
        tapped: false,
        commander: false,
    });
    let mut state = State::from_fixture(&catalog, game_fixture).unwrap();
    let hand = state
        .cards()
        .find(|card| card.definition == ADELINE)
        .unwrap()
        .reference();
    let spell = casting_characteristics(
        &state,
        &catalog,
        CastingSubject {
            source: hand,
            actor: A,
            origin: Zone::Hand,
        },
    )
    .unwrap();
    assert_eq!(
        (spell.zone, spell.power, spell.toughness),
        (Zone::Stack, Some(1), Some(4))
    );
    assert_eq!(state.object(hand).unwrap().zone, Zone::Hand);

    let permanent = state.move_object(hand, Zone::Battlefield, Some(A)).unwrap();
    assert_eq!(stats(&state, &catalog, permanent), (3, 5));
    state.add_counters(permanent, "+1/+1", 1).unwrap();
    assert_eq!(
        read_source_stat(&state, &catalog, permanent, EffectiveStat::Power).unwrap(),
        Some(4)
    );
    let power_count = QueryQuantity {
        predicate: ObjectPredicate {
            power: Some(PowerBound::AtLeast(4)),
            ..quantity.predicate.clone()
        },
        ..quantity
    };
    let context = MatchContext {
        controller: A,
        source: Some(permanent),
    };
    assert_eq!(
        read_quantity(&state, &catalog, &power_count, context, ReadStage::Complete).unwrap(),
        Some(1)
    );
    assert_eq!(
        read_quantity(
            &state,
            &catalog,
            &power_count,
            context,
            ReadStage::StablePublic
        )
        .unwrap_err()
        .code,
        ErrorCode::UnsupportedCapability
    );

    state.move_object(permanent, Zone::Graveyard, None).unwrap();
    assert_eq!(
        read_source_stat(&state, &catalog, permanent, EffectiveStat::Power).unwrap(),
        None
    );
}

fn equipment_count() -> QueryQuantity {
    QueryQuantity {
        domain: QueryDomain::AttachedToSource,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Artifact],
            subtypes_any: vec!["equipment".into()],
            ..ObjectPredicate::default()
        },
        reduction: QueryReduction::Count,
    }
}

#[test]
fn attachment_count_and_condition_use_the_current_reciprocal_link() {
    let (catalog, mut state) = set_fixture();
    let cub = permanent(&state, SKYHUNTER);
    let blade = permanent(&state, BONESPLITTER);
    assert_eq!(stats(&state, &catalog, cub), (3, 3));
    state.attach_to_object(blade, cub).unwrap();
    state.change_control(blade, B).unwrap();
    let count = equipment_count();
    let condition = PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Recipient,
        quantity: count.clone(),
        minimum: 1,
    };
    let kemba_context = MatchContext {
        controller: A,
        source: Some(cub),
    };
    assert_eq!(
        read_quantity(
            &state,
            &catalog,
            &count,
            kemba_context,
            ReadStage::StablePublic
        )
        .unwrap(),
        Some(1)
    );
    assert!(
        public_condition_holds(&state, &catalog, &condition, kemba_context, Some(cub)).unwrap()
    );
    assert_eq!(stats(&state, &catalog, cub), (6, 4));
    assert!(
        effective_creature(&state, &catalog, cub)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Flying)
    );

    state.move_object(blade, Zone::Exile, None).unwrap();
    assert_eq!(
        read_quantity(
            &state,
            &catalog,
            &count,
            kemba_context,
            ReadStage::StablePublic
        )
        .unwrap(),
        Some(0)
    );
    assert!(
        !public_condition_holds(&state, &catalog, &condition, kemba_context, Some(cub)).unwrap()
    );
    assert_eq!(stats(&state, &catalog, cub), (3, 3));
    assert!(
        !effective_creature(&state, &catalog, cub)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Flying)
    );
    state.move_object(cub, Zone::Graveyard, None).unwrap();
    assert_eq!(
        read_quantity(
            &state,
            &catalog,
            &count,
            kemba_context,
            ReadStage::StablePublic
        )
        .unwrap(),
        None
    );
}

#[test]
fn private_hand_quantity_reads_only_the_bound_controller_count() {
    let (catalog, mut state) = setup();
    let hand = state
        .cards()
        .find(|card| card.zone == Zone::Hand)
        .unwrap()
        .reference();
    let quantity = QueryQuantity {
        domain: QueryDomain::ControllerHandCount,
        predicate: ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        },
        reduction: QueryReduction::Count,
    };
    let context = MatchContext {
        controller: A,
        source: None,
    };
    assert_eq!(
        read_quantity(
            &state,
            &catalog,
            &quantity,
            context,
            ReadStage::StablePublic
        )
        .unwrap(),
        Some(1)
    );
    state.object_mut(hand).unwrap().definition = "unavailable private definition".into();
    assert_eq!(
        read_quantity(
            &state,
            &catalog,
            &quantity,
            context,
            ReadStage::StablePublic
        )
        .unwrap(),
        Some(1)
    );
    assert_eq!(
        read_quantity(
            &state,
            &catalog,
            &quantity,
            MatchContext {
                controller: B,
                source: None
            },
            ReadStage::StablePublic
        )
        .unwrap(),
        Some(0)
    );
    let filtered = QueryQuantity {
        predicate: ObjectPredicate {
            types_all: vec![CardType::Creature],
            ..quantity.predicate.clone()
        },
        ..quantity
    };
    assert_eq!(
        read_quantity(
            &state,
            &catalog,
            &filtered,
            context,
            ReadStage::StablePublic
        )
        .unwrap_err()
        .code,
        ErrorCode::UnsupportedCapability
    );
}

#[test]
fn public_power_sum_uses_completed_signed_stats_for_the_selected_controller() {
    let (catalog, mut state) = setup();
    let bears = permanent(&state, BEARS);
    let drake = permanent(&state, DRAKE);
    state.change_control(drake, A).unwrap();
    add_until_end_of_turn(
        &mut state,
        &catalog,
        bears,
        Modifier {
            power: -5,
            toughness: 0,
            keywords: vec![],
        },
    )
    .unwrap();
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
        reduction: QueryReduction::Sum(EffectiveStat::Power),
    };
    let context = MatchContext {
        controller: A,
        source: None,
    };
    assert_eq!(
        read_quantity(&state, &catalog, &quantity, context, ReadStage::Complete).unwrap(),
        Some(1)
    );
    assert_eq!(
        read_quantity(
            &state,
            &catalog,
            &quantity,
            context,
            ReadStage::StablePublic
        )
        .unwrap_err()
        .code,
        ErrorCode::UnsupportedCapability
    );
    state.change_control(drake, B).unwrap();
    assert_eq!(
        read_quantity(&state, &catalog, &quantity, context, ReadStage::Complete).unwrap(),
        Some(-2)
    );

    expire_end_of_turn(&mut state);
    state.change_control(drake, A).unwrap();
    add_until_end_of_turn(
        &mut state,
        &catalog,
        bears,
        Modifier {
            power: i32::MAX - 3,
            toughness: 0,
            keywords: Vec::new(),
        },
    )
    .unwrap();
    assert_eq!(
        read_quantity_wide(&state, &catalog, &quantity, context, ReadStage::Complete).unwrap(),
        Some(i64::from(i32::MAX) + 3)
    );
    assert_eq!(
        read_quantity(&state, &catalog, &quantity, context, ReadStage::Complete)
            .unwrap_err()
            .code,
        ErrorCode::InvalidState
    );
    add_until_end_of_turn(
        &mut state,
        &catalog,
        drake,
        Modifier {
            power: -7,
            toughness: 0,
            keywords: Vec::new(),
        },
    )
    .unwrap();
    assert_eq!(
        read_quantity(&state, &catalog, &quantity, context, ReadStage::Complete).unwrap(),
        Some(i32::MAX - 4)
    );
}

#[test]
fn commander_and_counter_conditions_follow_current_exact_facts() {
    let id = "befb211f-37ca-4083-98d4-9ff1f28be3f2";
    let mut definitions = witness_cards();
    let mut commander = card(
        id,
        "Goreclaw, Terror of Qal Sisma",
        CardType::Creature,
        ManaColor::Green,
        3,
        1,
    );
    commander.legendary = true;
    commander.power = Some(4);
    commander.toughness = Some(3);
    definitions.push(commander);
    let catalog = fixture_catalog(definitions).unwrap();
    let mut start = fixture();
    start.cards.push(FixtureCard {
        definition: id.into(),
        owner: A,
        controller: A,
        zone: Zone::Battlefield,
        tapped: false,
        commander: true,
    });
    let mut state = State::from_fixture(&catalog, start).unwrap();
    let source = permanent(&state, id);
    let context = MatchContext {
        controller: A,
        source: Some(source),
    };
    let owns_commander = PublicCondition::ControllerControlsOwnCommander;
    let counter = PublicCondition::SourceCounterAtLeast {
        counter: crate::game::artifacts::CounterKind::PlusOnePlusOne,
        minimum: 1,
    };
    assert!(public_condition_holds(&state, &catalog, &owns_commander, context, None).unwrap());
    assert!(!public_condition_holds(&state, &catalog, &counter, context, None).unwrap());
    state.add_counters(source, "+1/+1", 1).unwrap();
    assert!(public_condition_holds(&state, &catalog, &counter, context, None).unwrap());
    state.change_control(source, B).unwrap();
    for controller in [A, B] {
        assert!(
            !public_condition_holds(
                &state,
                &catalog,
                &owns_commander,
                MatchContext {
                    controller,
                    source: Some(source)
                },
                None
            )
            .unwrap()
        );
    }
    state.move_object(source, Zone::Graveyard, None).unwrap();
    assert!(!public_condition_holds(&state, &catalog, &counter, context, None).unwrap());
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

fn mana_ability(catalog: &Catalog, source: &str, color: ManaColor) -> String {
    catalog
        .card(source)
        .unwrap()
        .abilities
        .iter()
        .find(|ability| {
            matches!(&ability.kind, AbilityKind::Activated { activation } if
                matches!(&activation.result, ActivationResult::Mana(ManaOutput::FixedBundle(bundle))
                    if bundle[color.index()] == 1))
        })
        .unwrap()
        .id
        .clone()
}

fn cast_at_object(game: &mut Game, source: ObjectRef, ability: String, object: ObjectRef) {
    submit_offer(
        game,
        Action::Cast { source, ability },
        Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        },
    );
}

fn advance_to_next_turn(game: &mut Game, first_turn: u64) {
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
        submit_offer(game, action, Selection::default());
    }
    assert_eq!(game.snapshot().state().turn_sequence(), first_turn + 1);
}

fn play_growth_and_cleanup(catalog: Catalog) {
    let mana_ability = mana_ability(&catalog, FOREST, ManaColor::Green);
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
    cast_at_object(&mut game, spell, growth_ability, bears);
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

    advance_to_next_turn(&mut game, start.state().turn_sequence());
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

#[test]
#[ignore = "requires the reviewed real M2.1 card artifact in NP_NATIVE_GAME_PACK_V3"]
fn native_real_krenko_reads_post_counter_or_latest_departure_power() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("set NP_NATIVE_GAME_PACK_V3");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name: &str| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let (krenko, island, bounce) = (
        id("Krenko, Tin Street Kingpin"),
        id("Island"),
        id("Unsummon"),
    );
    let spell = |definition: &str| {
        catalog
            .card(definition)
            .unwrap()
            .spell_ability()
            .unwrap()
            .id
            .clone()
    };
    let pass = |game: &mut Game| submit_offer(game, Action::Pass, Selection::default());

    for leave in [false, true] {
        let mut start = fixture();
        start.cards = [
            (krenko.as_str(), A, Zone::Battlefield),
            (ANTHEM, A, Zone::Battlefield),
            (FOREST, A, Zone::Battlefield),
            (GROWTH, A, Zone::Hand),
            (island.as_str(), B, Zone::Battlefield),
            (bounce.as_str(), B, Zone::Hand),
        ]
        .map(|(definition, owner, zone)| FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        })
        .into_iter()
        .collect();
        let mut game = Game::from_checked_fixture(catalog.clone(), start).unwrap();
        let initial = game.snapshot();
        let source = permanent(initial.state(), &krenko);
        let forest = permanent(initial.state(), FOREST);
        let blue = permanent(initial.state(), &island);
        let hand = |definition: &str| {
            initial
                .state()
                .cards()
                .find(|card| card.definition == definition)
                .unwrap()
                .reference()
        };
        assert_eq!(stats(initial.state(), &catalog, source).0, 2);

        for _ in 0..10 {
            let actor = game.decision_owner().unwrap();
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            if decision
                .offers
                .iter()
                .any(|offer| offer.action == Action::DeclareAttackers)
            {
                break;
            }
            pass(&mut game);
        }
        submit_offer(
            &mut game,
            Action::DeclareAttackers,
            Selection {
                choices: vec![ChoiceInput {
                    slot: crate::game::combat::declaration_slot_id(source),
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: B },
                    }],
                }],
            },
        );

        if leave {
            submit_offer(
                &mut game,
                Action::Activate {
                    source: forest,
                    ability: mana_ability(&catalog, FOREST, ManaColor::Green),
                },
                Selection::default(),
            );
            cast_at_object(&mut game, hand(GROWTH), spell(GROWTH), source);
            pass(&mut game);
            pass(&mut game);
            assert_eq!(stats(game.snapshot().state(), &catalog, source).0, 5);

            pass(&mut game);
            assert_eq!(game.decision_owner(), Some(B));
            submit_offer(
                &mut game,
                Action::Activate {
                    source: blue,
                    ability: mana_ability(&catalog, &island, ManaColor::Blue),
                },
                Selection::default(),
            );
            cast_at_object(&mut game, hand(&bounce), spell(&bounce), source);
            pass(&mut game);
            pass(&mut game);
            let after_departure = game.snapshot();
            assert!(after_departure.state().object(source).is_err());
            assert_eq!(
                after_departure.state().card(source.id).unwrap().zone,
                Zone::Hand
            );
        }

        pass(&mut game);
        pass(&mut game);
        let result = game.snapshot();
        let goblins = result
            .state()
            .battlefield()
            .filter(|card| {
                card.controller == A
                    && catalog.card(&card.definition).is_some_and(|definition| {
                        definition.token && definition.name == "Goblin Token"
                    })
            })
            .count();
        assert_eq!(goblins, if leave { 5 } else { 3 });
        if !leave {
            assert_eq!(stats(result.state(), &catalog, source).0, 3);
        }
    }
}

#[test]
#[ignore = "requires the reviewed real M2.1 card artifact in NP_NATIVE_GAME_PACK_V3"]
fn native_real_kemba_counts_equipment_live_or_before_departure() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("set NP_NATIVE_GAME_PACK_V3");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name: &str| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let (kemba, plains, island, bounce) = (
        id("Kemba, Kha Regent"),
        id("Plains"),
        id("Island"),
        id("Unsummon"),
    );
    let equip = catalog
        .card(BONESPLITTER)
        .unwrap()
        .abilities
        .iter()
        .find(|ability| {
            ability
                .instructions
                .iter()
                .any(|instruction| matches!(instruction, Operation::AttachSource { .. }))
        })
        .unwrap()
        .id
        .clone();
    let bounce_ability = catalog
        .card(&bounce)
        .unwrap()
        .spell_ability()
        .unwrap()
        .id
        .clone();
    let pass = |game: &mut Game| submit_offer(game, Action::Pass, Selection::default());

    for leave in [false, true] {
        let mut start = fixture();
        start.cards = [
            (kemba.as_str(), A, Zone::Battlefield),
            (BONESPLITTER, A, Zone::Battlefield),
            (plains.as_str(), A, Zone::Battlefield),
            (plains.as_str(), A, Zone::Library),
            (island.as_str(), B, Zone::Battlefield),
            (island.as_str(), B, Zone::Library),
            (bounce.as_str(), B, Zone::Hand),
        ]
        .map(|(definition, owner, zone)| FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        })
        .into_iter()
        .collect();
        let mut game = Game::from_checked_fixture(catalog.clone(), start).unwrap();
        let initial = game.snapshot();
        let source = permanent(initial.state(), &kemba);
        let blade = permanent(initial.state(), BONESPLITTER);
        let white = permanent(initial.state(), &plains);
        let blue = permanent(initial.state(), &island);
        let bounce_ref = initial
            .state()
            .cards()
            .find(|card| card.definition == bounce)
            .unwrap()
            .reference();

        submit_offer(
            &mut game,
            Action::Activate {
                source: white,
                ability: mana_ability(&catalog, &plains, ManaColor::White),
            },
            Selection::default(),
        );
        submit_offer(
            &mut game,
            Action::Activate {
                source: blade,
                ability: equip.clone(),
            },
            Selection {
                choices: vec![ChoiceInput {
                    slot: "target_0".into(),
                    values: vec![ChoiceValue::Target {
                        target: Target::Object { object: source },
                    }],
                }],
            },
        );
        pass(&mut game);
        pass(&mut game);
        let equipped = game.snapshot();
        assert_eq!(
            crate::game::attachments::current_object_attachment(equipped.state(), blade)
                .unwrap()
                .unwrap()
                .recipient,
            source
        );

        advance_to_next_turn(&mut game, initial.state().turn_sequence());
        advance_to_next_turn(&mut game, initial.state().turn_sequence() + 1);
        let upkeep = game.snapshot();
        assert!(
            crate::game::scheduler::stack(upkeep.state())
                .iter()
                .any(|entry| entry.object.source == Some(source))
        );
        if leave {
            pass(&mut game);
            assert_eq!(game.decision_owner(), Some(B));
            submit_offer(
                &mut game,
                Action::Activate {
                    source: blue,
                    ability: mana_ability(&catalog, &island, ManaColor::Blue),
                },
                Selection::default(),
            );
            cast_at_object(&mut game, bounce_ref, bounce_ability.clone(), source);
            pass(&mut game);
            pass(&mut game);
            let departed = game.snapshot();
            assert!(departed.state().object(source).is_err());
            assert!(
                crate::game::attachments::current_object_attachment(departed.state(), blade)
                    .unwrap()
                    .is_none()
            );
        }
        pass(&mut game);
        pass(&mut game);
        let result = game.snapshot();
        let cats: Vec<_> = result
            .state()
            .battlefield()
            .filter(|card| {
                card.controller == A
                    && catalog.card(&card.definition).is_some_and(|definition| {
                        definition.token && definition.name == "Cat Token"
                    })
            })
            .collect();
        assert_eq!(cats.len(), 1);
        assert_eq!(stats(result.state(), &catalog, cats[0].reference()), (2, 2));
    }
}

#[test]
#[ignore = "requires the reviewed real M2.1 card artifact in NP_NATIVE_GAME_PACK_V3"]
fn native_real_glitters_counts_source_controller_after_aura_enters() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3")
        .expect("set NP_NATIVE_GAME_PACK_V3 to the reviewed M2.1 bundle");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name: &str| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let (glitters, thopter, plains) = (id("All That Glitters"), id("Ornithopter"), id("Plains"));
    let mut start = fixture();
    start.cards = [
        (glitters.as_str(), A, Zone::Hand),
        (plains.as_str(), A, Zone::Battlefield),
        (FOREST, A, Zone::Battlefield),
        (thopter.as_str(), A, Zone::Battlefield),
        (DRAKE, B, Zone::Battlefield),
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
    .collect();
    let mut game = Game::from_checked_fixture(catalog.clone(), start).unwrap();
    let before = game.snapshot();
    let aura = before
        .state()
        .cards()
        .find(|card| card.definition == glitters)
        .unwrap()
        .reference();
    let drake = permanent(before.state(), DRAKE);
    assert_eq!(stats(before.state(), &catalog, drake), (2, 2));

    for (land, color) in [
        (plains.as_str(), ManaColor::White),
        (FOREST, ManaColor::Green),
    ] {
        submit_offer(
            &mut game,
            Action::Activate {
                source: permanent(before.state(), land),
                ability: mana_ability(&catalog, land, color),
            },
            Selection::default(),
        );
    }
    let ability = catalog
        .card(&glitters)
        .unwrap()
        .spell_ability()
        .unwrap()
        .id
        .clone();
    cast_at_object(&mut game, aura, ability, drake);
    assert_eq!(stats(game.snapshot().state(), &catalog, drake), (2, 2));
    submit_offer(&mut game, Action::Pass, Selection::default());
    submit_offer(&mut game, Action::Pass, Selection::default());

    let after = game.snapshot();
    let aura = after.state().card(aura.id).unwrap();
    let relation =
        crate::game::attachments::current_object_attachment(after.state(), aura.reference())
            .unwrap()
            .unwrap();
    assert_eq!(relation.recipient, drake);
    assert_eq!(after.state().object(drake).unwrap().controller, B);
    assert_eq!(stats(after.state(), &catalog, drake), (4, 4));
    assert_eq!(
        stats(after.state(), &catalog, permanent(after.state(), &thopter)),
        (0, 2)
    );
}

#[test]
#[ignore = "requires the reviewed real V4 card artifact in NP_NATIVE_GAME_PACK_V4"]
fn native_real_v4_attachments_count_their_source_controller() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("set NP_NATIVE_GAME_PACK_V4");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name: &str| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .as_str()
    };
    let (armor, plate, plains) = (id("Armored Ascension"), id("Empyrial Plate"), id("Plains"));
    let mut start = fixture();
    start.cards = [
        (armor, A, Zone::Hand),
        (FOREST, A, Zone::Hand),
        (plate, A, Zone::Battlefield),
        (BEARS, A, Zone::Battlefield),
        (BEARS, B, Zone::Battlefield),
        (plains, A, Zone::Battlefield),
        (plains, A, Zone::Battlefield),
        (plains, A, Zone::Battlefield),
        (FOREST, A, Zone::Battlefield),
        (FOREST, A, Zone::Battlefield),
        (FOREST, A, Zone::Battlefield),
        (plains, B, Zone::Battlefield),
        (plains, B, Zone::Hand),
        (FOREST, A, Zone::Library),
        (FOREST, B, Zone::Library),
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
    .collect();
    let mut game = Game::from_checked_fixture(catalog.clone(), start).unwrap();
    let initial = game.snapshot();
    let initial = initial.state();
    let find = |definition: &str, owner, zone| {
        initial
            .cards()
            .find(|card| card.definition == definition && card.owner == owner && card.zone == zone)
            .unwrap()
            .reference()
    };
    let own_bears = find(BEARS, A, Zone::Battlefield);
    let rival_bears = find(BEARS, B, Zone::Battlefield);
    let equipment = find(plate, A, Zone::Battlefield);
    let aura = find(armor, A, Zone::Hand);
    let hand_land = find(FOREST, A, Zone::Hand);
    let equip = catalog
        .card(plate)
        .unwrap()
        .abilities
        .iter()
        .find(|ability| {
            ability
                .instructions
                .iter()
                .any(|instruction| matches!(instruction, Operation::AttachSource { .. }))
        })
        .unwrap()
        .id
        .clone();
    let armor_spell = catalog
        .card(armor)
        .unwrap()
        .spell_ability()
        .unwrap()
        .id
        .clone();
    let tap = |game: &mut Game, land, definition, color| {
        submit_offer(
            game,
            Action::Activate {
                source: land,
                ability: mana_ability(&catalog, definition, color),
            },
            Selection::default(),
        );
    };
    let resolve = |game: &mut Game| {
        submit_offer(game, Action::Pass, Selection::default());
        submit_offer(game, Action::Pass, Selection::default());
    };
    let observed = |game: &Game, viewer, controller, reference| {
        let view = game.observe(Viewer::Seat(viewer)).unwrap();
        let player = view
            .players
            .into_iter()
            .find(|row| row.seat == controller)
            .unwrap();
        let card = player
            .battlefield
            .into_iter()
            .find(|row| row.reference == reference)
            .unwrap();
        (
            card.power,
            card.toughness,
            card.keywords.contains(&Keyword::Flying),
        )
    };

    assert_eq!(observed(&game, A, A, own_bears), (Some(2), Some(2), false));
    let mut forests = initial
        .battlefield()
        .filter(|card| card.definition == FOREST && card.controller == A)
        .map(|card| card.reference());
    for land in forests.by_ref().take(2) {
        tap(&mut game, land, FOREST, ManaColor::Green);
    }
    submit_offer(
        &mut game,
        Action::Activate {
            source: equipment,
            ability: equip,
        },
        Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: own_bears },
                }],
            }],
        },
    );
    assert_eq!(observed(&game, B, A, own_bears), (Some(2), Some(2), false));
    resolve(&mut game);
    assert_eq!(observed(&game, B, A, own_bears), (Some(4), Some(4), false));
    let rival_view = game.observe(Viewer::Seat(B)).unwrap();
    let public_a = rival_view.players.iter().find(|row| row.seat == A).unwrap();
    assert_eq!(public_a.hand_count, 2);
    assert!(public_a.hand.is_empty());

    tap(&mut game, forests.next().unwrap(), FOREST, ManaColor::Green);
    for card in initial
        .battlefield()
        .filter(|card| card.definition == plains && card.controller == A)
    {
        tap(&mut game, card.reference(), plains, ManaColor::White);
    }
    cast_at_object(&mut game, aura, armor_spell, rival_bears);
    assert_eq!(observed(&game, B, A, own_bears), (Some(3), Some(3), false));
    assert_eq!(
        observed(&game, A, B, rival_bears),
        (Some(2), Some(2), false)
    );
    resolve(&mut game);
    assert_eq!(observed(&game, A, B, rival_bears), (Some(5), Some(5), true));

    submit_offer(
        &mut game,
        Action::PlayLand { source: hand_land },
        Selection::default(),
    );
    assert_eq!(observed(&game, B, A, own_bears), (Some(2), Some(2), false));
    assert_eq!(observed(&game, B, B, rival_bears), (Some(5), Some(5), true));
}

#[test]
#[ignore = "requires the frozen real M2 card artifact in NP_NATIVE_GAME_PACK_V2"]
fn native_real_skill_protects_an_artifact_creature_from_a_prior_bolt() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V2")
        .expect("set NP_NATIVE_GAME_PACK_V2 to the frozen M2 bundle");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name: &str| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let (skill, bolt, body, plains, mountain) = (
        id("Blacksmith's Skill"),
        id("Lightning Bolt"),
        id("Ornithopter"),
        id("Plains"),
        id("Mountain"),
    );
    let mut start_fixture = fixture();
    start_fixture.cards = [
        (&body, A, Zone::Battlefield),
        (&plains, A, Zone::Battlefield),
        (&plains, A, Zone::Battlefield),
        (&skill, A, Zone::Hand),
        (&skill, A, Zone::Hand),
        (&mountain, B, Zone::Battlefield),
        (&bolt, B, Zone::Hand),
        (&mountain, B, Zone::Library),
    ]
    .map(|(definition, owner, zone)| FixtureCard {
        definition: definition.clone(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    })
    .into_iter()
    .collect();
    let mut game = Game::from_checked_fixture(catalog.clone(), start_fixture).unwrap();
    let start = game.snapshot();
    let refs = |definition: &str, zone| {
        start
            .state()
            .cards()
            .filter(|card| card.definition == definition && card.zone == zone)
            .map(Card::reference)
            .collect::<Vec<_>>()
    };
    let [body_ref] = refs(&body, Zone::Battlefield)[..] else {
        panic!("expected one Ornithopter")
    };
    let [first_skill, other_skill] = refs(&skill, Zone::Hand)[..] else {
        panic!("expected two Skill copies")
    };
    let bolt_ref = refs(&bolt, Zone::Hand)[0];
    let white_source = refs(&plains, Zone::Battlefield)[0];
    let red_source = refs(&mountain, Zone::Battlefield)[0];
    let spell = |definition: &str| {
        catalog
            .card(definition)
            .unwrap()
            .spell_ability()
            .unwrap()
            .id
            .clone()
    };

    assert_eq!(game.decision_owner(), Some(A));
    submit_offer(&mut game, Action::Pass, Selection::default());
    assert_eq!(game.decision_owner(), Some(B));
    submit_offer(
        &mut game,
        Action::Activate {
            source: red_source,
            ability: mana_ability(&catalog, &mountain, ManaColor::Red),
        },
        Selection::default(),
    );
    cast_at_object(&mut game, bolt_ref, spell(&bolt), body_ref);
    submit_offer(&mut game, Action::Pass, Selection::default());
    assert_eq!(game.decision_owner(), Some(A));
    submit_offer(
        &mut game,
        Action::Activate {
            source: white_source,
            ability: mana_ability(&catalog, &plains, ManaColor::White),
        },
        Selection::default(),
    );
    cast_at_object(&mut game, first_skill, spell(&skill), body_ref);
    assert_eq!(stats(game.snapshot().state(), &catalog, body_ref), (0, 2));
    submit_offer(&mut game, Action::Pass, Selection::default());
    submit_offer(&mut game, Action::Pass, Selection::default());

    let protected = effective_creature(game.snapshot().state(), &catalog, body_ref)
        .unwrap()
        .unwrap();
    assert_eq!((protected.power, protected.toughness), (2, 4));
    assert!(protected.has_keyword(Keyword::Hexproof));
    assert!(protected.has_keyword(Keyword::Indestructible));
    let choice = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let recast = choice
        .offers
        .iter()
        .find(|offer| {
            matches!(offer.action,
        Action::Cast { source, .. } if source == other_skill)
        })
        .unwrap();
    assert!(recast.choices.iter().any(|slot| slot.id == "target_0"
        && slot.options.contains(&ChoiceValue::Target {
            target: Target::Object { object: body_ref }
        })));

    submit_offer(&mut game, Action::Pass, Selection::default());
    submit_offer(&mut game, Action::Pass, Selection::default());
    let after_bolt = game.snapshot();
    assert_eq!(
        after_bolt.state().card(bolt_ref.id).unwrap().zone,
        Zone::Graveyard
    );
    assert_eq!(
        after_bolt.state().object(body_ref).unwrap().marked_damage,
        0
    );
    advance_to_next_turn(&mut game, start.state().turn_sequence());
    let cleared = effective_creature(game.snapshot().state(), &catalog, body_ref)
        .unwrap()
        .unwrap();
    assert_eq!((cleared.power, cleared.toughness), (0, 2));
    assert_eq!(cleared.keywords, vec![Keyword::Flying]);
}
