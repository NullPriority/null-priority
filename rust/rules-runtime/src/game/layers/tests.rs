#[allow(unused_imports)] use crate::game::ext_prelude::*;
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
use crate::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, ErrorCode, Selection, Target, Viewer,
};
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
        layout: Default::default(),
        secondary_face: None,
        id: id.into(),
        name: name.into(),
        card_types: vec![card_type],
        world: false,
        legendary: false,
        snow: false,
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
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }],
        source: CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        },
            saga_final_chapter: None,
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
                    granted_abilities: Vec::new(),
                    power: 1,
                    toughness: 1,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            }
            .into(),
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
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
            granted_abilities: Vec::new(),
            power: 3,
            toughness: 3,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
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
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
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
fn characteristic_definitions_follow_the_source_across_zones_without_changing_identity() {
    use crate::game::artifacts::{CharacteristicDefinition, fixture_ability, fixture_catalog_v6};

    let mut party = card(BEARS, "Party member", CardType::Creature, ManaColor::Green, 1, 1);
    party.power = Some(2);
    party.toughness = Some(2);
    party.subtypes = vec!["human".into()];
    party.abilities.push(fixture_ability(
        format!("{BEARS}:static:front:n1"),
        AbilityKind::CharacteristicDefinition { definition: CharacteristicDefinition::AdditionalPartyTypes },
        vec![], vec![],
    ));
    let mut chromatic = card(DRAKE, "All colors", CardType::Artifact, ManaColor::Colorless, 4, 0);
    chromatic.abilities.push(fixture_ability(
        format!("{DRAKE}:static:front:n1"),
        AbilityKind::CharacteristicDefinition { definition: CharacteristicDefinition::AllColors },
        vec![], vec![],
    ));
    let mut malformed = party.clone();
    malformed.abilities[1].targets = vec![TargetRequirement::Creature];
    assert!(fixture_catalog_v6(vec![malformed]).is_err());

    let catalog = fixture_catalog_v6(vec![party, chromatic]).unwrap();
    let fixture = Fixture {
        game_id: "characteristic-definition-zones".into(), seed: 63, first_player: A,
        config: GameConfig::default(),
        players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
        cards: [BEARS, DRAKE].into_iter().map(|definition| FixtureCard {
            definition: definition.into(), owner: A, controller: A, zone: Zone::Hand,
            tapped: false, commander: false,
        }).collect(),
    };
    let mut state = State::from_fixture(&catalog, fixture).unwrap();
    let mut member = state.cards().find(|object| object.definition == BEARS).unwrap().reference();
    let mut artifact = state.cards().find(|object| object.definition == DRAKE).unwrap().reference();
    for zone in [Zone::Hand, Zone::Battlefield, Zone::Graveyard, Zone::Exile] {
        assert_eq!(state.object(member).unwrap().zone, zone);
        let facts = np_rules_layers::forms::early_facts(&super::runtime_host::RuntimeLayerHost, &state, &catalog, state.object(member).unwrap()).unwrap();
        for subtype in ["human", "cleric", "rogue", "warrior", "wizard"] {
            assert!(facts.subtypes.iter().any(|actual| actual == subtype));
        }
        assert!(!facts.all_creature_types);
        let facts = np_rules_layers::forms::early_facts(&super::runtime_host::RuntimeLayerHost, &state, &catalog, state.object(artifact).unwrap()).unwrap();
        assert_eq!(facts.colors.len(), 5);
        assert!(facts.colors.contains(&ManaColor::Blue));
        assert!(facts.colors.contains(&ManaColor::Red));
        assert!(catalog.card(DRAKE).unwrap().color_identity.is_empty());
        let Some(next) = (match zone {
            Zone::Hand => Some(Zone::Battlefield),
            Zone::Battlefield => Some(Zone::Graveyard),
            Zone::Graveyard => Some(Zone::Exile),
            _ => None,
        }) else { break };
        member = state.move_object(member, next, Some(A)).unwrap();
        artifact = state.move_object(artifact, next, Some(A)).unwrap();
    }
}

#[test]
fn transformed_face_uses_its_live_defined_stats_with_the_same_occurrence() {
    use crate::game::artifacts::{CardFaceDefinition, CardLayout, fixture_catalog_v6};
    use crate::game::state::FaceState;

    let mut source = card(BEARS, "Militia", CardType::Creature, ManaColor::White, 1, 1);
    source.layout = CardLayout::Transform;
    source.power = Some(2);
    source.toughness = Some(2);
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature], ..Default::default()
        },
        reduction: QueryReduction::Count,
    };
    let abilities = [EffectiveStat::Power, EffectiveStat::Toughness].into_iter().map(|characteristic| {
        let mut ability = source.abilities[0].clone();
        let axis = if characteristic == EffectiveStat::Power { "power" } else { "toughness" };
        ability.id = format!("{BEARS}:static:back:n1:{axis}");
        ability.kind = AbilityKind::StatDefinition {
            definition: DefinedStat { characteristic, quantity: quantity.clone(), offset: 0 },
        };
        ability
    }).collect();
    source.secondary_face = Some(CardFaceDefinition {
        face_id: "back".into(), name: "Cult Leader".into(), card_types: vec![CardType::Creature],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
        power: None, toughness: None, loyalty: None, defense: None,
        keywords: vec![], colors: vec![ManaColor::White], mana_cost: None, aura_enchant: None,
        saga_final_chapter: None, abilities,
    });
    let mut helper = card(DRAKE, "Cultist", CardType::Creature, ManaColor::White, 1, 1);
    helper.power = Some(1);
    helper.toughness = Some(1);
    let catalog = fixture_catalog_v6(vec![source, helper]).unwrap();
    let fixture = Fixture {
        game_id: "back-defined-stats".into(), seed: 19, first_player: A, config: GameConfig::default(),
        players: ["A","B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
        cards: [(BEARS, A, Zone::Battlefield), (DRAKE, A, Zone::Hand), (DRAKE, B, Zone::Battlefield)]
            .into_iter().map(|(definition, owner, zone)| FixtureCard {
                definition: definition.into(), owner, controller: owner, zone, tapped: false, commander: false,
            }).collect(),
    };
    let mut state = State::from_fixture(&catalog, fixture).unwrap();
    let source = state.battlefield().find(|card| card.definition == BEARS).unwrap().reference();
    let helper = state.cards().find(|card| card.definition == DRAKE && card.owner == A).unwrap().reference();
    assert_eq!(stats(&state, &catalog, source), (2, 2));
    assert_eq!(state.transform_object(&catalog, source).unwrap(), FaceState::Back);
    assert_eq!(state.object(source).unwrap().reference(), source);
    assert_eq!(stats(&state, &catalog, source), (1, 1));
    state.move_object(helper, Zone::Battlefield, Some(A)).unwrap();
    assert_eq!(stats(&state, &catalog, source), (2, 2));
    state.add_counters(source, "+1/+1", 1).unwrap();
    assert_eq!(stats(&state, &catalog, source), (3, 3));
    assert_eq!(state.transform_object(&catalog, source).unwrap(), FaceState::Front);
    assert_eq!(stats(&state, &catalog, source), (3, 3));
}

#[test]
fn double_stat_counter_and_zone_keyword_follow_incarnation() {
    let (catalog, mut state) = setup();
    let bears = permanent(&state, BEARS);
    state.add_counters(bears, "+2/+2", 1).unwrap();
    add_zone_object_keywords(&mut state, &catalog, bears, vec![Keyword::Flying]).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (5, 5));
    state.change_control(bears, B).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (4, 4));
    assert!(effective_creature(&state, &catalog, bears).unwrap().unwrap().has_keyword(Keyword::Flying));
    let departed = state.move_object(bears, Zone::Graveyard, None).unwrap();
    let returned = state.move_object(departed, Zone::Battlefield, Some(A)).unwrap();
    assert_eq!(stats(&state, &catalog, returned), (3, 3));
    assert!(!effective_creature(&state, &catalog, returned).unwrap().unwrap().has_keyword(Keyword::Flying));
}

#[test]
fn regeneration_prohibition_clears_on_cleanup_and_departure() {
    let (_, mut state) = setup();
    let bears = permanent(&state, BEARS);
    state.regeneration_prohibited.push(bears);
    crate::game::events::expire_regeneration_shields(&mut state);
    assert!(state.regeneration_prohibited.is_empty());
    state.regeneration_prohibited.push(bears);
    state.move_object(bears, Zone::Graveyard, None).unwrap();
    assert!(!state.regeneration_prohibited.contains(&bears));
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
fn attachment_only_read_never_skips_a_recipient_or_invalid_link() {
    let (catalog, mut state) = set_fixture();
    let bears = permanent(&state, BEARS);
    let drake = permanent(&state, DRAKE);
    let blade = permanent(&state, BONESPLITTER);
    for name in [ANTHEM, SKYHUNTER] {
        let source = permanent(&state, name);
        state.move_object(source, Zone::Graveyard, None).unwrap();
    }
    state.attach_to_object(blade, bears).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (4, 2));
    let plain = CharacteristicRead::new(&state, &catalog).current(drake).unwrap().unwrap();
    assert_eq!((plain.power, plain.toughness), (Some(2), Some(2)));
    assert!(plain.keywords.contains(&Keyword::Flying));
    state.add_counters(drake, "+1/+1", 1).unwrap();
    assert_eq!(stats(&state, &catalog, drake), (3, 3));
    state.object_mut(bears).unwrap().attachments.clear();
    assert!(CharacteristicRead::new(&state, &catalog).current(bears).is_err());
}

#[test]
fn ordinary_read_preserves_temporary_effects_without_static_sources() {
    let (catalog, mut state) = setup();
    let anthem = permanent(&state, ANTHEM);
    let bears = permanent(&state, BEARS);
    state.move_object(anthem, Zone::Graveyard, None).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (2, 2));
    add_until_end_of_turn(&mut state, &catalog, bears, growth(&catalog)).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (5, 5));
}

#[test]
fn target_reads_share_only_facts_at_one_immutable_state() {
    let (catalog, mut state) = setup();
    let bears = permanent(&state, BEARS);
    let first = {
        let read = CharacteristicRead::new(&state, &catalog);
        let a = read.target_facts(bears).unwrap().unwrap();
        let b = read.target_facts(bears).unwrap().unwrap();
        assert!(std::sync::Arc::ptr_eq(&a, &b));
        assert_eq!(a.as_ref(), &read.current(bears).unwrap().unwrap());
        a
    };
    add_until_end_of_turn(&mut state, &catalog, bears, growth(&catalog)).unwrap();
    let updated = CharacteristicRead::new(&state, &catalog).target_facts(bears).unwrap().unwrap();
    assert_eq!((first.power, updated.power), (Some(3), Some(6)));
    state.move_object(bears, Zone::Exile, None).unwrap();
    let arrived = state.card(bears.id).unwrap().reference();
    let next = CharacteristicRead::new(&state, &catalog);
    assert!(next.target_facts(bears).unwrap().is_none());
    assert_eq!(next.target_facts(arrived).unwrap().unwrap().zone, Zone::Exile);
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
    assert!(validate_journal(&state, &catalog).is_ok());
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
        granted_abilities: Vec::new(),
        power: 0,
        toughness: 0,
        keywords: vec![Keyword::Flying, Keyword::Haste],
        remove_keywords: Vec::new(),
        protection: Vec::new(),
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
        granted_abilities: Vec::new(),
        power: i32::MAX,
        toughness: 0,
        keywords: Vec::new(),
        remove_keywords: Vec::new(),
        protection: Vec::new(),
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
        base_toughness_timestamp: None,
        suppressed_damage_rule: None,
        duration: Duration::UntilEndOfTurn,
        applied_turn,
        modifier: growth(&catalog),
        declaration_rule: None,
        keyword_timestamp: None,
        keyword_loss: Vec::new(),
        added_card_types: Vec::new(),
        added_subtypes: Vec::new(),
        replaced_creature_type: None,
        creature_subtype_set: None,
        replaced_basic_land_type: None,
        base_power: None,
        base_toughness: None,
        set_colors: None,
        add_color: None,
        retain_types: false,
        retain_creature_subtypes: false,
        remove_all_abilities: false,
        switch_pt: false,
        copy_values: None,
        copy_timestamp: None,
        grants_enchant_creature: false,
    });
    assert_eq!(
        validate_journal(&state, &catalog).unwrap_err().code,
        ErrorCode::InvalidState
    );
}

#[test]
fn timed_modifier_wire_rejects_unsupported_protection_grant() {
    let (catalog, state) = setup();
    let entry = TimedModifier {
        target: permanent(&state, BEARS),
        base_toughness_timestamp: None,
        suppressed_damage_rule: None,
        duration: Duration::UntilEndOfTurn,
        applied_turn: state.turn_sequence(),
        modifier: growth(&catalog),
        declaration_rule: None,
        keyword_timestamp: None,
        keyword_loss: Vec::new(),
        added_card_types: Vec::new(),
        added_subtypes: Vec::new(),
        replaced_creature_type: None,
        creature_subtype_set: None,
        replaced_basic_land_type: None,
        base_power: None,
        base_toughness: None,
        set_colors: None,
        add_color: None,
        retain_types: false,
        retain_creature_subtypes: false,
        remove_all_abilities: false,
        switch_pt: false,
        copy_values: None,
        copy_timestamp: None,
        grants_enchant_creature: false,
    };
    let mut unsupported = serde_json::to_value(entry).unwrap();
    unsupported["protection"] = serde_json::json!([{"kind": "creature"}]);
    let error = serde_json::from_value::<TimedModifier>(unsupported).unwrap_err();
    assert!(error.to_string().contains("unknown field `protection`"));
}

#[test]
fn pre_v5_catalog_rejects_timed_declaration_rules() {
    use crate::game::combat::declaration_rules::DeclarationRestriction;

    let (catalog, mut state) = setup();
    assert!(catalog.schema_version() < 5);
    let target = permanent(&state, BEARS);
    assert_eq!(
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            target,
            DeclarationRestriction::CantBlock,
        )
        .unwrap_err()
        .code,
        ErrorCode::InvalidArtifact
    );
    assert!(state.continuous_effects.is_empty());
    let entry = TimedModifier {
        target,
        base_toughness_timestamp: None,
        suppressed_damage_rule: None,
        duration: Duration::UntilEndOfTurn,
        applied_turn: state.turn_sequence(),
        modifier: Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        declaration_rule: Some(DeclarationRestriction::CantBlock),
        keyword_timestamp: None,
        keyword_loss: Vec::new(),
        added_card_types: Vec::new(),
        added_subtypes: Vec::new(),
        replaced_creature_type: None,
        creature_subtype_set: None,
        replaced_basic_land_type: None,
        base_power: None,
        base_toughness: None,
        set_colors: None,
        add_color: None,
        retain_types: false,
        retain_creature_subtypes: false,
        remove_all_abilities: false,
        switch_pt: false,
        copy_values: None,
        copy_timestamp: None,
        grants_enchant_creature: false,
    };
    state.continuous_effects.push(entry);
    assert_eq!(
        validate_journal(&state, &catalog).unwrap_err().code,
        ErrorCode::InvalidState
    );
}

#[test]
fn controller_hand_base_stats_freeze_the_count_and_the_cohort() {
    use crate::game::artifacts::fixture_catalog_v6;
    let mut creature=card(BEARS,"recipient",CardType::Creature,ManaColor::Green,1,1);
    creature.power=Some(4);
    creature.toughness=Some(4);
    let mut opponent=card(DRAKE,"opponent",CardType::Creature,ManaColor::Blue,1,1);
    opponent.power=Some(3);
    opponent.toughness=Some(3);
    let catalog=fixture_catalog_v6(vec![creature,opponent]).unwrap();
    let mut fixture=fixture();
    fixture.cards.retain(|card|card.definition==BEARS||card.definition==DRAKE);
    fixture.cards.extend((0..2).map(|_|FixtureCard{
        definition:BEARS.into(),owner:A,controller:A,zone:Zone::Hand,tapped:false,commander:false,
    }));
    let mut state=State::from_fixture(&catalog,fixture).unwrap();
    let recipient=permanent(&state,BEARS);
    let foe=permanent(&state,DRAKE);
    assert!(set_controller_creature_bases_to_hand_size(&mut state,&catalog,A).unwrap());
    assert_eq!(stats(&state,&catalog,recipient),(2,2));
    assert_eq!(stats(&state,&catalog,foe),(3,3));
    let late=state.card(state.objects_in(A,Zone::Hand)[0]).unwrap().reference();
    let late=state.move_object(late,Zone::Battlefield,Some(A)).unwrap();
    assert_eq!(stats(&state,&catalog,recipient),(2,2));
    assert_eq!(stats(&state,&catalog,late),(4,4));
    expire_end_of_turn(&mut state);
    assert_eq!(stats(&state,&catalog,recipient),(4,4));
}

#[test]
fn subtype_set_timestamps_preserve_equipment_and_modifier_snapshot() {
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::instruction::CreatureSubtypeSet;
    let mut creature = card(BEARS, "test creature", CardType::Creature, ManaColor::Green, 1, 1);
    creature.card_types.push(CardType::Artifact);
    creature.subtypes = vec!["bear".into(), "equipment".into()];
    creature.power = Some(3);
    creature.toughness = Some(3);
    let mut other = card(DRAKE, "bystander", CardType::Creature, ManaColor::Blue, 1, 1);
    other.power = Some(2);
    other.toughness = Some(2);
    let catalog = fixture_catalog_v6(vec![creature,other]).unwrap();
    let mut fixture = fixture();
    fixture.cards.retain(|card| card.definition == BEARS || card.definition == DRAKE);
    let mut state = State::from_fixture(&catalog,fixture).unwrap();
    let target = permanent(&state,BEARS);
    let bystander = permanent(&state,DRAKE);
    let read = |state:&State,object| current_characteristics(state,&catalog,object).unwrap().unwrap();
    add_creature_subtype_set_until_end_of_turn(&mut state,&catalog,&[target],CreatureSubtypeSet::All,Some([2,0])).unwrap();
    assert!(read(&state,target).all_creature_types);
    assert!(!read(&state,bystander).all_creature_types);
    add_creature_subtype_set_until_end_of_turn(&mut state,&catalog,&[target],CreatureSubtypeSet::None,None).unwrap();
    assert!(!read(&state,target).all_creature_types);
    assert_eq!(read(&state,target).subtypes,vec!["equipment"]);
    assert_eq!(read(&state,target).power,Some(5));
    set_creature_type_until_end_of_turn(&mut state,&catalog,&[target],"elf".to_owned()).unwrap();
    assert!(read(&state,target).subtypes.contains(&"elf".to_owned()));
    assert!(read(&state,target).subtypes.contains(&"equipment".to_owned()));
    validate_journal(&state,&catalog).unwrap();
    expire_end_of_turn(&mut state);
    assert!(read(&state,target).subtypes.contains(&"bear".to_owned()));
    assert_eq!(read(&state,target).power,Some(3));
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
                        granted_abilities: Vec::new(),
                        power: 2,
                        toughness: 0,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
        AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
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
                    spend_restriction: None,
                    requirements: Default::default(),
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
            mode_count: None,
            target_groups: Vec::new(),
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
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        id: format!("{SKYHUNTER}:fixture:equipped"),
        kind: AbilityKind::QualifiedContinuous {
            modifier: QualifiedContinuousModifier {
                control_change: None,
                base: ContinuousModifier {
                    recipients: RecipientBinding::SourceObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 1,
                        toughness: 1,
                        keywords: vec![Keyword::Flying],
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                },
                condition: Some(PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: equipment_count(),
                    minimum: 1,
                }),
                quantity: None,
                exclude_recipient_from_quantity: false,
                recipient_quantity: None,
                protection: Vec::new(),
                declaration_rules: Vec::new(),
                form: None,
                form_changes: Vec::new(),
                hexproof_from: Vec::new(),
                hexproof_from_qualities: Vec::new(),
                granted_abilities: Vec::new(),
                all_creature_types: false,
                leveler_bands: None,
                station_symbols: None,
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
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
            granted_abilities: Vec::new(),
            power: 1,
            toughness: 1,
            keywords: vec![Keyword::Trample],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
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
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: vec![Keyword::Hexproof, Keyword::Indestructible],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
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
    let power_predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        power: Some(PowerBound::AtLeast(4)),
        ..ObjectPredicate::default()
    };
    let battlefield_modifier = ContinuousModifier {
        recipients: RecipientBinding::Battlefield {
            predicate: power_predicate.clone(),
        },
        modifier: Modifier {
            granted_abilities: Vec::new(),
            power: 1,
            toughness: 1,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
    };
    // Wave 8: Battlefield bindings with completed-fact predicates are deferred and require schema v6.
    assert!(battlefield_modifier.validate().is_ok());
    assert!(battlefield_modifier.requires_v6());

    let attached_modifier = ContinuousModifier {
        recipients: RecipientBinding::AttachedObject {
            predicate: power_predicate,
        },
        modifier: Modifier {
            granted_abilities: Vec::new(),
            power: 1,
            toughness: 1,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
    };
    assert_eq!(
        attached_modifier.validate().unwrap_err().code,
        ErrorCode::UnsupportedCapability
    );
}

#[test]
fn counter_defined_stats_follow_the_current_incarnation_in_all_zones() {
    use crate::game::artifacts::{fixture_catalog_v6, instruction::CounterKind};
    let mut source = card(ADELINE, "Counter witness", CardType::Creature, ManaColor::Green, 1, 1);
    let age = QueryQuantity {
        domain: QueryDomain::SourceCounter { counter: CounterKind::Age },
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    for characteristic in [EffectiveStat::Power, EffectiveStat::Toughness] {
        let mut ability = source.abilities[0].clone();
        ability.id = format!("{ADELINE}:fixture:{characteristic:?}");
        ability.kind = AbilityKind::StatDefinition {
            definition: DefinedStat {
                characteristic,
                quantity: QueryQuantity {
                    domain: QueryDomain::Sum { terms: vec![age.clone(), age.clone()] },
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                offset: 1,
            },
        };
        source.abilities.push(ability);
    }
    let catalog = fixture_catalog_v6(vec![source]).unwrap();
    let mut initial = fixture();
    initial.cards = vec![FixtureCard {
        definition: ADELINE.into(), owner: A, controller: A, zone: Zone::Hand,
        tapped: false, commander: false,
    }];
    let mut state = State::from_fixture(&catalog, initial).unwrap();
    let hand = state.cards().next().unwrap().reference();
    let on_stack = casting_characteristics(&state, &catalog, CastingSubject {
        source: hand, actor: A, origin: Zone::Hand,
    }).unwrap();
    assert_eq!((on_stack.power, on_stack.toughness), (Some(1), Some(1)));
    let first = state.move_object(hand, Zone::Battlefield, Some(A)).unwrap();
    state.add_counters(first, "age", 2).unwrap();
    assert_eq!(stats(&state, &catalog, first), (5, 5));
    let restored: State = serde_json::from_slice(&serde_json::to_vec(&state).unwrap()).unwrap();
    assert_eq!(stats(&restored, &catalog, first), (5, 5));
    let grave = state.move_object(first, Zone::Graveyard, None).unwrap();
    let returned = state.move_object(grave, Zone::Battlefield, Some(A)).unwrap();
    assert_ne!(first, returned);
    assert_eq!(stats(&state, &catalog, returned), (1, 1));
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
                offset: 0,
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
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

#[test]
fn live_definitions_deduplicate_land_names_and_add_zones_without_crossing_controllers() {
    use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, quantity::ZoneScope};
    let mut source = card(ADELINE, "Stat witness", CardType::Creature, ManaColor::Green, 1, 1);
    let controlled = ControllerRelation::ContextController;
    let elves = |zone, controller| QueryQuantity {
        domain: if zone == Zone::Graveyard {
            QueryDomain::Graveyard { scope: ZoneScope::Controller }
        } else { QueryDomain::Battlefield },
        predicate: ObjectPredicate {
            zones:vec![zone], controller, subtypes_all:vec!["elf".into()],
            token:(zone == Zone::Graveyard).then_some(false), ..Default::default()
        },
        reduction:QueryReduction::Count,
    };
    let names = QueryQuantity {
        domain:QueryDomain::Battlefield,
        predicate:ObjectPredicate {
            zones:vec![Zone::Battlefield], controller:controlled,
            types_all:vec![CardType::Land], ..Default::default()
        },
        reduction:QueryReduction::DistinctPublicNames,
    };
    let sum = QueryQuantity {
        domain:QueryDomain::Sum { terms:vec![
            elves(Zone::Battlefield, controlled),
            elves(Zone::Graveyard, ControllerRelation::Any),
        ]},
        predicate:ObjectPredicate::default(), reduction:QueryReduction::Count,
    };
    for (characteristic, quantity) in [(EffectiveStat::Power, names), (EffectiveStat::Toughness, sum)] {
        source.abilities.push(fixture_ability(format!("{ADELINE}:fixture:{characteristic:?}"),
            AbilityKind::StatDefinition {definition:DefinedStat {characteristic, quantity, offset:0}},
            vec![], vec![]));
    }
    let mut definitions = witness_cards();
    let elf = definitions.iter_mut().find(|card| card.id == BEARS).unwrap();
    elf.subtypes = vec!["elf".into()];
    definitions.push(source);
    let catalog = fixture_catalog_v6(definitions).unwrap();
    let mut setup = fixture();
    setup.cards = [
        (ADELINE,A,Zone::Battlefield),(FOREST,A,Zone::Battlefield),(FOREST,A,Zone::Battlefield),
        (BEARS,A,Zone::Battlefield),(BEARS,A,Zone::Graveyard),(BEARS,B,Zone::Graveyard),
    ].into_iter().map(|(id,owner,zone)| FixtureCard {
        definition:id.into(), owner, controller:owner, zone, tapped:false, commander:false,
    }).collect();
    let mut state = State::from_fixture(&catalog,setup).unwrap();
    let subject = permanent(&state,ADELINE);
    assert_eq!(stats(&state,&catalog,subject),(1,2));
    let field_elf = permanent(&state,BEARS);
    let grave = state.move_object(field_elf, Zone::Graveyard, None).unwrap();
    assert_eq!(stats(&state,&catalog,subject),(1,2));
    state.move_object(grave, Zone::Exile, None).unwrap();
    assert_eq!(stats(&state,&catalog,subject),(1,1));
}

#[test]
fn characteristic_definition_live_life_mana_and_named_counters_read_current_game() {
    use crate::game::artifacts::instruction::CounterKind;
    use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};

    let battlefield = |ty, exclude_source| ObjectPredicate {
        controller: ControllerRelation::ContextController,
        zones: vec![Zone::Battlefield],
        types_all: vec![ty],
        exclude_source,
        ..Default::default()
    };
    let life = QueryQuantity {
        domain: QueryDomain::ControllerLifeTotal,
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    let mana = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: battlefield(CardType::Creature, true),
        reduction: QueryReduction::SumManaValue,
    };
    let counters = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: battlefield(CardType::Land, false),
        reduction: QueryReduction::NamedCounterTotal(CounterKind::PlusOnePlusOne),
    };

    for (quantity, first, next) in [(life, 40, 33), (mana, 3, 0), (counters, 0, 2)] {
        let mut subject = card(ADELINE, "Live characteristic fixture", CardType::Creature, ManaColor::Green, 4, 1);
        for characteristic in [EffectiveStat::Power, EffectiveStat::Toughness] {
            subject.abilities.push(fixture_ability(
                format!("{ADELINE}:live:{characteristic:?}"),
                AbilityKind::StatDefinition { definition: DefinedStat {
                    characteristic, quantity: quantity.clone(), offset: 0,
                } },
                vec![], vec![],
            ));
        }
        let mut definitions = witness_cards();
        definitions.push(subject);
        let bear = definitions.iter_mut().find(|card| card.id == BEARS).unwrap();
        bear.mana_cost = Some(ManaCost {generic: 3, colored: [0; 6]});
        let catalog = fixture_catalog_v6(definitions).unwrap();
        let mut setup = fixture();
        setup.cards.retain(|card| card.definition != ANTHEM);
        setup.cards.push(FixtureCard {
            definition: ADELINE.into(), owner: A, controller: A, zone: Zone::Battlefield,
            tapped: false, commander: false,
        });
        let mut state = State::from_fixture(&catalog, setup).unwrap();
        let source = permanent(&state, ADELINE);
        assert_eq!(stats(&state, &catalog, source), (first, first));
        state.add_life(A, -7).unwrap();
        state.add_life(B, -13).unwrap();
        let bear = permanent(&state, BEARS);
        state.change_control(bear, B).unwrap();
        let land = permanent(&state, FOREST);
        state.add_counters(land, "+1/+1", 2).unwrap();
        state.add_counters(land, "charge", 4).unwrap();
        assert_eq!(stats(&state, &catalog, source), (next, next));
        if quantity.domain == QueryDomain::ControllerLifeTotal {
            let exile = state.move_object(source, Zone::Exile, None).unwrap();
            let facts = current_characteristics(&state, &catalog, exile).unwrap().unwrap();
            assert_eq!((facts.power, facts.toughness), (Some(33), Some(33)));
        }
    }
}

#[test]
fn opponent_defining_stats_follow_visible_counts_and_chosen_color_incarnation() {
    use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
    use crate::game::artifacts::quantity::OpponentCharacteristicMetric as Metric;
    use crate::game::events::{self, ZoneProgress, ZoneProposal, ZoneSelection};
    use crate::game::artifacts::EntryRule;
    let c = SeatId(2);
    let stats = |state: &State, catalog: &Catalog, object: ObjectRef| {
        let facts = current_characteristics(state, catalog, object).unwrap()
            .expect("the exact incarnation must remain present in its current zone");
        facts.power.zip(facts.toughness)
            .expect("the characteristic-defining abilities set both stats in all zones")
    };
    let hand = |seat, definition: &str| FixtureCard {
        definition: definition.into(), owner: seat, controller: seat, zone: Zone::Hand,
        tapped: false, commander: false,
    };
    for metric in [Metric::LargestHand, Metric::HalfHighestLifeRoundedUp, Metric::PermanentsOfSourceChosenColor] {
        let mut subject = card(ADELINE, "Opponent CDA fixture", CardType::Creature, ManaColor::Green, 1, 1);
        if metric == Metric::PermanentsOfSourceChosenColor {
            subject.abilities.push(fixture_ability(format!("{ADELINE}:color"),
                AbilityKind::Entry { rule: EntryRule::ChooseColor }, vec![], vec![]));
        }
        for characteristic in [EffectiveStat::Power, EffectiveStat::Toughness] {
            subject.abilities.push(fixture_ability(format!("{ADELINE}:{characteristic:?}"),
                AbilityKind::StatDefinition {definition: DefinedStat {
                    characteristic,
                    quantity: QueryQuantity { domain: QueryDomain::OpponentCharacteristicValue(metric),
                        predicate: ObjectPredicate::default(), reduction: QueryReduction::Count },
                    offset: 0,
                }}, vec![], vec![]));
        }
        let mut definitions = witness_cards();
        definitions.push(subject);
        let catalog = fixture_catalog_v6(definitions).unwrap();
        let mut setup = fixture();
        setup.cards.retain(|card| card.definition != ANTHEM && card.zone != Zone::Hand);
        setup.players.push(FixturePlayer { label: "C".into(), life: 41 });
        setup.cards.extend([hand(A, ADELINE), hand(B, FOREST), hand(B, FOREST), hand(c, FOREST)]);
        let mut state = State::from_fixture(&catalog, setup).unwrap();
        let source = state.cards().find(|card| card.definition == ADELINE).unwrap().reference();
        assert_eq!(state.object(source).unwrap().zone, Zone::Hand);
        match metric {
            Metric::LargestHand => {
                assert_eq!(stats(&state,&catalog,source), (2,2));
                let extra = state.cards().find(|card| card.zone == Zone::Hand && card.owner == B)
                    .unwrap().reference();
                state.move_object(extra, Zone::Graveyard, None).unwrap();
                assert_eq!(stats(&state,&catalog,source), (1,1));
            }
            Metric::HalfHighestLifeRoundedUp => {
                assert_eq!(stats(&state,&catalog,source), (21,21));
                state.add_life(c, -4).unwrap();
                state.add_life(A, 100).unwrap();
                assert_eq!(stats(&state,&catalog,source), (20,20));
            }
            Metric::PermanentsOfSourceChosenColor => {
                assert_eq!(stats(&state,&catalog,source), (0,0));
                let enter = ZoneProposal::for_object(&state,source,Zone::Battlefield,Some(A)).unwrap();
                let ZoneProgress::Awaiting(waiting) = events::prepare_zone_change(&state,&catalog,vec![enter]).unwrap()
                    else { panic!("expected native color choice"); };
                let ZoneProgress::Complete(plan) = events::resume_zone_change(&state,&catalog,waiting,
                    ZoneSelection::ChooseColor { color: ManaColor::Green }).unwrap()
                    else { panic!("color choice did not finish"); };
                let arrival = events::commit_zone_change(&mut state,&catalog,plan).unwrap()[0].object;
                let bear = permanent(&state,BEARS);
                let initial = stats(&state,&catalog,arrival);
                state.change_control(bear,B).unwrap();
                assert_eq!(stats(&state,&catalog,arrival),(initial.0+1,initial.1+1));
                let exile = state.move_object(arrival,Zone::Exile,None).unwrap();
                assert_eq!(state.object(exile).unwrap().zone, Zone::Exile);
                assert_eq!(stats(&state,&catalog,exile),(0,0));
            }
        }
    }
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
fn live_doubled_hand_size_and_entry_protection_rebind_after_zone_change() {
    use crate::game::artifacts::{fixture_catalog_v6,fixture_ability,EntryRule};
    use crate::game::artifacts::protection::ProtectionQuality;
    let mut source = card(ADELINE,"Entry witness",CardType::Creature,ManaColor::White,2,1);
    let count=QueryQuantity {
        domain:QueryDomain::ControllerHandCount, predicate:ObjectPredicate {
            zones:vec![Zone::Hand],..Default::default()
        }, reduction:QueryReduction::Count,
    };
    for axis in [EffectiveStat::Power,EffectiveStat::Toughness] {
        source.abilities.push(fixture_ability(format!("{ADELINE}:fixture:{axis:?}"),
            AbilityKind::StatDefinition {definition:DefinedStat {
                characteristic:axis, offset:0, quantity:QueryQuantity {
                    domain:QueryDomain::Sum {terms:vec![count.clone(),count.clone()]},
                    predicate:ObjectPredicate::default(),reduction:QueryReduction::Count,
                }
            }},vec![],vec![]));
    }
    source.abilities.push(fixture_ability(format!("{ADELINE}:fixture:entry"),
        AbilityKind::Entry {rule:EntryRule::ChooseColor},vec![],vec![]));
    let modifier=QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients:RecipientBinding::SourceObject {predicate:ObjectPredicate {
                zones:vec![Zone::Battlefield],..Default::default()
            }},
            modifier:Modifier {
                granted_abilities:vec![], power:0,toughness:0,keywords:vec![],
                remove_keywords:vec![],protection:vec![],
            },
        },
        condition:None,quantity:None,exclude_recipient_from_quantity:false,recipient_quantity:None,
        protection:vec![ProtectionQuality::SourceEntryColor],declaration_rules:vec![],
        form:None,form_changes:vec![],hexproof_from:vec![],hexproof_from_qualities:vec![],
        granted_abilities:vec![],all_creature_types:false,leveler_bands:None,station_symbols:None,
        control_change:None,
    };
    source.abilities.push(fixture_ability(format!("{ADELINE}:fixture:protection"),
        AbilityKind::QualifiedContinuous {modifier},vec![],vec![]));
    let catalog=fixture_catalog_v6(vec![source]).unwrap();
    let mut setup=fixture();
    setup.cards=[A,A,A,B].into_iter().map(|owner| FixtureCard {
        definition:ADELINE.into(),owner,controller:owner,zone:Zone::Hand,tapped:false,commander:false
    }).collect();
    let mut state=State::from_fixture(&catalog,setup).unwrap();
    let hand = state.card(state.objects_in(A,Zone::Hand)[0]).unwrap().reference();
    let first=state.move_object(hand,Zone::Battlefield,Some(A)).unwrap();
    state.install_entry_color(first,ManaColor::Blue).unwrap();
    assert_eq!(stats(&state,&catalog,first),(4,4));
    let mut restored:State=serde_json::from_slice(&serde_json::to_vec(&state).unwrap()).unwrap();
    assert_eq!(current_characteristics(&restored,&catalog,first).unwrap().unwrap().protection,
        [ProtectionQuality::Color(ManaColor::Blue)]);
    let second=restored.card(restored.objects_in(A,Zone::Hand)[0]).unwrap().reference();
    restored.move_object(second,Zone::Graveyard,None).unwrap();
    assert_eq!(stats(&restored,&catalog,first),(2,2));
    let exiled=restored.move_object(first,Zone::Exile,None).unwrap();
    let returned=restored.move_object(exiled,Zone::Battlefield,Some(A)).unwrap();
    restored.install_entry_color(returned,ManaColor::Green).unwrap();
    assert_eq!(current_characteristics(&restored,&catalog,returned).unwrap().unwrap().protection,
        [ProtectionQuality::Color(ManaColor::Green)]);
    assert_eq!(restored.chosen_color(first),None);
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
            granted_abilities: Vec::new(),
            power: -5,
            toughness: 0,
            keywords: vec![],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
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
            granted_abilities: Vec::new(),
            power: i32::MAX - 3,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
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
            granted_abilities: Vec::new(),
            power: -7,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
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

#[test]
#[ignore = "requires the reviewed M2.3 roster in NP_NATIVE_GAME_PACK_V5"]
fn native_real_intangible_virtue_reads_current_tokens_of_its_controller() {
    use crate::game::state::ObjectKind;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed M2.3 artifact path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let virtue = id("Intangible Virtue");
    let secure = id("Secure the Wastes");
    let plains = id("Plains");
    let mut start = fixture();
    start.cards = [
        (virtue.as_str(), A, Zone::Battlefield),
        (BEARS, A, Zone::Battlefield),
        (secure.as_str(), A, Zone::Hand),
        (plains.as_str(), A, Zone::Battlefield),
        (plains.as_str(), A, Zone::Battlefield),
        (secure.as_str(), B, Zone::Hand),
        (plains.as_str(), B, Zone::Battlefield),
        (plains.as_str(), B, Zone::Battlefield),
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
    let initial = initial.state();
    let bears = permanent(initial, BEARS);
    let spell_ability = catalog
        .card(&secure)
        .unwrap()
        .spell_ability()
        .unwrap()
        .id
        .clone();
    let white_ability = mana_ability(&catalog, &plains, ManaColor::White);
    let cast = |game: &mut Game, seat| {
        assert_eq!(game.decision_owner(), Some(seat));
        for land in initial
            .battlefield()
            .filter(|card| card.controller == seat && card.definition == plains)
        {
            submit_offer(
                game,
                Action::Activate {
                    source: land.reference(),
                    ability: white_ability.clone(),
                },
                Selection::default(),
            );
        }
        let source = initial
            .cards()
            .find(|card| card.owner == seat && card.definition == secure)
            .unwrap()
            .reference();
        submit_offer(
            game,
            Action::Cast {
                source,
                ability: spell_ability.clone(),
            },
            Selection {
                choices: vec![ChoiceInput {
                    slot: "x".into(),
                    values: vec![ChoiceValue::Number { value: 1 }],
                }],
            },
        );
    };
    let pass = |game: &mut Game| submit_offer(game, Action::Pass, Selection::default());
    cast(&mut game, A);
    pass(&mut game);
    cast(&mut game, B);
    pass(&mut game);
    pass(&mut game);
    pass(&mut game);
    pass(&mut game);

    let assert_stats = |game: &Game| {
        let snapshot = game.snapshot();
        let state = snapshot.state();
        for (seat, size, vigilance) in [(A, 2, true), (B, 1, false)] {
            let token = state
                .battlefield()
                .find(|card| card.controller == seat && card.kind == ObjectKind::Token)
                .unwrap()
                .reference();
            let facts = current_characteristics(state, &catalog, token)
                .unwrap()
                .unwrap();
            assert_eq!((facts.power, facts.toughness), (Some(size), Some(size)));
            assert_eq!(facts.has_keyword(Keyword::Vigilance), vigilance);
        }
        let facts = current_characteristics(state, &catalog, bears)
            .unwrap()
            .unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(2), Some(2)));
        assert!(!facts.has_keyword(Keyword::Vigilance));
    };
    assert_stats(&game);
    let wire = serde_json::to_vec(&game.snapshot()).unwrap();
    let reloaded = Game::restore(catalog.clone(), serde_json::from_slice(&wire).unwrap()).unwrap();
    assert_stats(&reloaded);
}

#[test]
#[ignore = "requires the reviewed M2.3 roster in NP_NATIVE_GAME_PACK_V5"]
fn native_real_atlas_and_idol_require_live_controller_conditions() {
    use crate::game::events::controller_created_token_this_turn;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed M2.3 artifact path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let atlas = id("Endless Atlas");
    let idol = id("Idol of Oblivion");
    let plains = id("Plains");
    let secure = id("Secure the Wastes");
    let mut start = fixture();
    start.cards = [
        (atlas.as_str(), A, Zone::Battlefield),
        (idol.as_str(), A, Zone::Battlefield),
        (FOREST, A, Zone::Battlefield),
        (FOREST, A, Zone::Battlefield),
        (FOREST, A, Zone::Hand),
        (plains.as_str(), A, Zone::Battlefield),
        (plains.as_str(), A, Zone::Battlefield),
        (secure.as_str(), A, Zone::Hand),
        (FOREST, B, Zone::Battlefield),
        (FOREST, B, Zone::Battlefield),
        (FOREST, B, Zone::Battlefield),
        (plains.as_str(), B, Zone::Battlefield),
        (plains.as_str(), B, Zone::Battlefield),
        (secure.as_str(), B, Zone::Hand),
        (FOREST, A, Zone::Library),
        (FOREST, A, Zone::Library),
        (FOREST, A, Zone::Library),
        (FOREST, B, Zone::Library),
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
    let initial = initial.state();
    let draw_ability = |id: &str| {
        catalog
            .card(id)
            .unwrap()
            .abilities
            .iter()
            .find(|ability| {
                ability
                    .instructions
                    .iter()
                    .any(|op| matches!(op, Operation::Draw { .. }))
            })
            .unwrap()
            .id
            .clone()
    };
    let draw_with_atlas = Action::Activate {
        source: permanent(initial, &atlas),
        ability: draw_ability(&atlas),
    };
    let draw_with_idol = Action::Activate {
        source: permanent(initial, &idol),
        ability: draw_ability(&idol),
    };
    let secure_ability = catalog
        .card(&secure)
        .unwrap()
        .spell_ability()
        .unwrap()
        .id
        .clone();
    let has_offer = |game: &Game, action: &Action| {
        game.observe(Viewer::Seat(A))
            .unwrap()
            .decision
            .unwrap()
            .offers
            .iter()
            .any(|offer| &offer.action == action)
    };
    let pass = |game: &mut Game| submit_offer(game, Action::Pass, Selection::default());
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
    let make_token = |game: &mut Game, seat| {
        assert_eq!(game.decision_owner(), Some(seat));
        for land in initial
            .battlefield()
            .filter(|card| card.definition == plains && card.controller == seat)
        {
            tap(game, land.reference(), &plains, ManaColor::White);
        }
        let source = initial
            .cards()
            .find(|card| card.definition == secure && card.owner == seat)
            .unwrap()
            .reference();
        submit_offer(
            game,
            Action::Cast {
                source,
                ability: secure_ability.clone(),
            },
            Selection {
                choices: vec![ChoiceInput {
                    slot: "x".into(),
                    values: vec![ChoiceValue::Number { value: 1 }],
                }],
            },
        );
        pass(game);
        pass(game);
    };

    assert!(!has_offer(&game, &draw_with_atlas));
    assert!(!has_offer(&game, &draw_with_idol));
    pass(&mut game);
    make_token(&mut game, B);
    assert!(controller_created_token_this_turn(
        game.snapshot().state(),
        B
    ));
    assert!(!has_offer(&game, &draw_with_idol));
    assert!(!has_offer(&game, &draw_with_atlas));

    let third_forest = initial
        .cards()
        .find(|card| card.definition == FOREST && card.owner == A && card.zone == Zone::Hand)
        .unwrap()
        .reference();
    submit_offer(
        &mut game,
        Action::PlayLand {
            source: third_forest,
        },
        Selection::default(),
    );
    assert!(has_offer(&game, &draw_with_atlas));
    assert!(!has_offer(&game, &draw_with_idol));
    for land in initial
        .battlefield()
        .filter(|card| card.definition == FOREST && card.controller == A)
    {
        tap(&mut game, land.reference(), FOREST, ManaColor::Green);
    }
    submit_offer(&mut game, draw_with_atlas, Selection::default());
    pass(&mut game);
    pass(&mut game);
    assert_eq!(
        game.snapshot().state().objects_in(A, Zone::Library).len(),
        2
    );

    make_token(&mut game, A);
    assert!(controller_created_token_this_turn(
        game.snapshot().state(),
        A
    ));
    let saved = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut game = Game::restore(catalog.clone(), serde_json::from_slice(&saved).unwrap()).unwrap();
    assert!(has_offer(&game, &draw_with_idol));
    submit_offer(&mut game, draw_with_idol.clone(), Selection::default());
    pass(&mut game);
    pass(&mut game);
    assert_eq!(
        game.snapshot().state().objects_in(A, Zone::Library).len(),
        1
    );

    let turn = game.snapshot().state().turn_sequence();
    advance_to_next_turn(&mut game, turn);
    advance_to_next_turn(&mut game, turn + 1);
    let checkpoint = game.snapshot();
    assert!(!controller_created_token_this_turn(checkpoint.state(), A));
    assert!(checkpoint.state().battlefield().any(|card| {
        card.controller == A && card.kind == crate::game::state::ObjectKind::Token
    }));
    assert!(!has_offer(&game, &draw_with_idol));
}

#[test]
fn land_type_replacement_expires_on_the_current_controllers_untap_and_preserves_older_set() {
    use crate::game::artifacts::{fixture_catalog_v6,entry::BasicLandType};
    let land = witness_cards().into_iter().find(|card| card.id == FOREST)
        .expect("the Forest fixture has its V6 land mana ability");
    let catalog=fixture_catalog_v6(vec![land]).unwrap();
    let mut fixture=fixture();
    fixture.cards.retain(|row| row.definition==FOREST && row.zone==Zone::Battlefield);
    let mut state=State::from_fixture(&catalog,fixture).unwrap();
    crate::game::events::enable_event_time(&mut state).unwrap();
    let subject=permanent(&state,FOREST);
    set_basic_land_type_for_duration(&mut state,&catalog,&[subject],BasicLandType::Island,Duration::ZoneObject).unwrap();
    set_basic_land_type_for_duration(&mut state,&catalog,&[subject],BasicLandType::Swamp,Duration::UntilRecipientControllerUntap).unwrap();
    let types=|state:&State| current_characteristics(state,&catalog,subject).unwrap().unwrap().subtypes;
    assert!(types(&state).iter().any(|kind|kind.eq_ignore_ascii_case("swamp")));
    assert!(!types(&state).iter().any(|kind|kind.eq_ignore_ascii_case("island")));
    state.change_control(subject,B).unwrap();
    let wire=serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
    let mut state=serde_json::from_slice::<Snapshot>(&wire).unwrap().restore(&catalog).unwrap();
    expire_end_of_turn(&mut state);
    expire_on_recipient_controller_untap(&mut state,A);
    assert!(types(&state).iter().any(|kind|kind.eq_ignore_ascii_case("swamp")));
    expire_on_recipient_controller_untap(&mut state,B);
    assert!(types(&state).iter().any(|kind|kind.eq_ignore_ascii_case("island")));
    assert!(!types(&state).iter().any(|kind|kind.eq_ignore_ascii_case("swamp")));
}

#[test]
fn added_color_obeys_layer_five_timestamps_and_falls_off_at_cleanup() {
    use crate::game::artifacts::fixture_catalog_v6;
    let mut bear=card(BEARS,"Color specimen",CardType::Creature,ManaColor::Green,1,1);
    bear.power=Some(2);
    bear.toughness=Some(2);
    let catalog=fixture_catalog_v6(vec![bear]).unwrap();
    let mut fixture=fixture();
    fixture.cards.retain(|row|row.definition==BEARS);
    let mut state=State::from_fixture(&catalog,fixture).unwrap();
    let subject=permanent(&state,BEARS);
    let colors=|state:&State|current_characteristics(state,&catalog,subject).unwrap().unwrap().colors;
    add_permanent_color_until_end_of_turn(&mut state,&catalog,subject,ManaColor::Blue).unwrap();
    assert_eq!(colors(&state),vec![ManaColor::Green,ManaColor::Blue]);
    set_source_characteristics_until_end_of_turn(&mut state,&catalog,subject,
        None,None,None,Some(Vec::new()),None,Vec::new(),false,false,false).unwrap();
    assert!(colors(&state).is_empty());
    add_permanent_color_until_end_of_turn(&mut state,&catalog,subject,ManaColor::Red).unwrap();
    assert_eq!(colors(&state),vec![ManaColor::Red]);
    validate_journal(&state,&catalog).unwrap();
    expire_end_of_turn(&mut state);
    assert_eq!(colors(&state),vec![ManaColor::Green]);
    assert!(add_permanent_color_until_end_of_turn(&mut state,&catalog,subject,ManaColor::Colorless).is_err());
}

#[test]
#[ignore = "requires the reviewed M2.3 roster in NP_NATIVE_GAME_PACK_V5"]
fn native_real_color_entry_controls_static_grants_and_mana_per_incarnation() {
    use crate::game::scheduler::Step;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed M2.3 artifact path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let island = id("Island");
    let roil = id("Into the Roil");
    let ring = id("Sol Ring");

    for (name, cost, enters_tapped, snow) in [
        ("Heraldic Banner", 3, false, false),
        ("Coldsteel Heart", 2, true, true),
    ] {
        let source_id = id(name);
        let mut start = fixture();
        start.cards = [
            (source_id.as_str(), A, Zone::Hand),
            (roil.as_str(), A, Zone::Hand),
            (ring.as_str(), A, Zone::Hand),
            (island.as_str(), A, Zone::Battlefield),
            (BEARS, A, Zone::Battlefield),
            (BEARS, B, Zone::Battlefield),
            (DRAKE, A, Zone::Battlefield),
            (FOREST, A, Zone::Library),
            (FOREST, B, Zone::Library),
        ]
        .into_iter()
        .chain(std::iter::repeat_n((FOREST, A, Zone::Battlefield), 6))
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
        let lookup = |definition: &str, owner| {
            initial
                .cards()
                .find(|card| card.definition == definition && card.owner == owner)
                .unwrap()
                .reference()
        };
        let own_bears = lookup(BEARS, A);
        let opposing_bears = lookup(BEARS, B);
        let own_drake = lookup(DRAKE, A);
        let initial_source = lookup(&source_id, A);
        let forests: Vec<_> = initial
            .battlefield()
            .filter(|card| card.controller == A && card.definition == FOREST)
            .map(|card| card.reference())
            .collect();
        let spell_ability = catalog
            .card(&source_id)
            .unwrap()
            .spell_ability()
            .unwrap()
            .id
            .clone();
        let mana = catalog
            .card(&source_id)
            .unwrap()
            .abilities
            .iter()
            .find(|ability| {
                matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Mana(ManaOutput::ChosenColor))
            })
            .unwrap()
            .id
            .clone();
        let pay = |game: &mut Game, land, definition: &str, color| {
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
        let choose = |choice: &str| Selection {
            choices: vec![ChoiceInput {
                slot: "entry_color".into(),
                values: vec![ChoiceValue::Option { id: choice.into() }],
            }],
        };
        for &land in &forests[..cost] {
            pay(&mut game, land, FOREST, ManaColor::Green);
        }
        submit_offer(
            &mut game,
            Action::Cast {
                source: initial_source,
                ability: spell_ability.clone(),
            },
            Selection::default(),
        );
        resolve(&mut game);
        let held = game.snapshot();
        let before_arrival = held.state().card(initial_source.id).unwrap();
        assert_eq!(before_arrival.zone, Zone::Stack);
        assert_eq!(held.state().chosen_color(before_arrival.reference()), None);
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let saved = serde_json::to_vec(&held).unwrap();
        game = Game::restore(catalog.clone(), serde_json::from_slice(&saved).unwrap()).unwrap();
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|row| row.action == Action::Choose)
            .unwrap();
        assert_eq!(
            game.submit(&Command {
                pilot: A,
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: offer.id,
                selection: choose("C"),
            })
            .unwrap_err()
            .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), saved);
        submit_offer(&mut game, Action::Choose, choose("G"));
        let chosen = game.snapshot();
        let present = chosen.state().card(initial_source.id).unwrap();
        let current = present.reference();
        assert_eq!(present.zone, Zone::Battlefield);
        assert_eq!(present.tapped, enters_tapped);
        let facts = current_characteristics(chosen.state(), &catalog, current)
            .unwrap()
            .unwrap();
        assert_eq!(facts.snow, snow);
        assert_eq!(chosen.state().chosen_color(current), Some(ManaColor::Green));
        assert_eq!(chosen.state().chosen_color(initial_source), None);
        assert_eq!(
            stats(chosen.state(), &catalog, own_bears),
            (if enters_tapped { 2 } else { 3 }, 2)
        );
        assert_eq!(stats(chosen.state(), &catalog, opposing_bears), (2, 2));
        assert_eq!(stats(chosen.state(), &catalog, own_drake), (2, 2));

        let tap_choice = Action::Activate {
            source: current,
            ability: mana,
        };
        if enters_tapped {
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            assert!(
                !decision
                    .offers
                    .iter()
                    .any(|offer| offer.action == tap_choice)
            );
            let turn = chosen.state().turn_sequence();
            advance_to_next_turn(&mut game, turn);
            advance_to_next_turn(&mut game, turn + 1);
            for _ in 0..8 {
                if game.observe(Viewer::Seat(A)).unwrap().turn.step == Step::PrecombatMain {
                    break;
                }
                submit_offer(&mut game, Action::Pass, Selection::default());
            }
            let observation = game.observe(Viewer::Seat(A)).unwrap();
            assert_eq!(
                (observation.turn.active, observation.turn.step),
                (A, Step::PrecombatMain)
            );
        }
        submit_offer(&mut game, tap_choice, Selection::default());
        let produced = game.snapshot();
        let pool = produced.state().player(A).unwrap().mana;
        let mut expected = [0; 6];
        expected[ManaColor::Green.index()] = 1;
        assert_eq!(pool, expected);
        let persisted = serde_json::to_vec(&produced).unwrap();
        game = Game::restore(catalog.clone(), serde_json::from_slice(&persisted).unwrap()).unwrap();
        let restored = game.snapshot();
        let [lot] = restored.state().mana_source_lots(A).unwrap() else {
            panic!("one designated mana activation must yield one producing lot");
        };
        assert_eq!(
            (lot.source, lot.bundle, lot.snow),
            (current, expected, snow)
        );
        if enters_tapped {
            let ring_source = lookup(&ring, A);
            let ability = catalog
                .card(&ring)
                .unwrap()
                .spell_ability()
                .unwrap()
                .id
                .clone();
            submit_offer(
                &mut game,
                Action::Cast {
                    source: ring_source,
                    ability,
                },
                Selection::default(),
            );
            assert!(
                game.snapshot()
                    .state()
                    .mana_source_lots(A)
                    .unwrap()
                    .is_empty()
            );
            resolve(&mut game);
            assert_eq!(
                game.snapshot().state().card(ring_source.id).unwrap().zone,
                Zone::Battlefield
            );
            continue;
        }

        pay(&mut game, lookup(&island, A), &island, ManaColor::Blue);
        let bounce = catalog
            .card(&roil)
            .unwrap()
            .spell_ability()
            .unwrap()
            .id
            .clone();
        cast_at_object(&mut game, lookup(&roil, A), bounce, current);
        resolve(&mut game);
        let removed = game.snapshot();
        let in_hand = removed.state().card(initial_source.id).unwrap();
        assert_eq!(in_hand.zone, Zone::Hand);
        assert_eq!(removed.state().chosen_color(current), None);
        assert_eq!(removed.state().chosen_color(in_hand.reference()), None);
        assert_eq!(stats(removed.state(), &catalog, own_bears), (2, 2));
        for &land in &forests[cost..] {
            pay(&mut game, land, FOREST, ManaColor::Green);
        }
        submit_offer(
            &mut game,
            Action::Cast {
                source: in_hand.reference(),
                ability: spell_ability,
            },
            Selection::default(),
        );
        resolve(&mut game);
        submit_offer(&mut game, Action::Choose, choose("U"));
        let returned = game.snapshot();
        let replacement = returned
            .state()
            .card(initial_source.id)
            .unwrap()
            .reference();
        assert_ne!(replacement, current);
        assert_eq!(
            returned.state().chosen_color(replacement),
            Some(ManaColor::Blue)
        );
        assert_eq!(stats(returned.state(), &catalog, own_bears), (2, 2));
        assert_eq!(stats(returned.state(), &catalog, own_drake), (3, 2));
    }
}

#[test]
#[ignore = "requires the verified snow mana control artifact in NP_NATIVE_SNOW_PACK_V5"]
fn native_real_snow_land_and_nonsnow_rider_keep_distinct_paid_lots() {
    let path = std::env::var_os("NP_NATIVE_SNOW_PACK_V5").expect("verified snow mana control pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let snow_land = id("Snow-Covered Forest");
    let growth = id("Wild Growth");
    let coldsteel = id("Coldsteel Heart");
    let mut start = fixture();
    start.cards = [
        (snow_land.as_str(), Zone::Battlefield),
        (FOREST, Zone::Battlefield),
        (growth.as_str(), Zone::Hand),
        (coldsteel.as_str(), Zone::Hand),
    ]
    .map(|(definition, zone)| FixtureCard {
        definition: definition.into(),
        owner: A,
        controller: A,
        zone,
        tapped: false,
        commander: false,
    })
    .into_iter()
    .collect();
    let mut game = Game::from_checked_fixture(catalog.clone(), start).unwrap();
    let initial = game.snapshot();
    let initial = initial.state();
    let hosted_land = permanent(initial, &snow_land);
    let ordinary_land = permanent(initial, FOREST);
    let card_ref = |definition: &str| {
        initial
            .cards()
            .find(|card| card.definition == definition)
            .unwrap()
            .reference()
    };
    let spell = |definition: &str| {
        catalog
            .card(definition)
            .unwrap()
            .spell_ability()
            .unwrap()
            .id
            .clone()
    };
    let tap = |game: &mut Game, source, definition: &str| {
        submit_offer(
            game,
            Action::Activate {
                source,
                ability: mana_ability(&catalog, definition, ManaColor::Green),
            },
            Selection::default(),
        );
    };
    let resolve = |game: &mut Game| {
        submit_offer(game, Action::Pass, Selection::default());
        submit_offer(game, Action::Pass, Selection::default());
    };

    tap(&mut game, ordinary_land, FOREST);
    cast_at_object(&mut game, card_ref(&growth), spell(&growth), hosted_land);
    resolve(&mut game);
    let attached = game.snapshot();
    let rider = permanent(attached.state(), &growth);
    assert_eq!(
        crate::game::attachments::current_object_attachment(attached.state(), rider)
            .unwrap()
            .unwrap()
            .recipient,
        hosted_land
    );
    for (object, snow) in [(hosted_land, true), (rider, false)] {
        let facts = current_characteristics(attached.state(), &catalog, object)
            .unwrap()
            .unwrap();
        assert_eq!(facts.snow, snow);
    }

    tap(&mut game, hosted_land, &snow_land);
    let persisted = serde_json::to_vec(&game.snapshot()).unwrap();
    game = Game::restore(catalog.clone(), serde_json::from_slice(&persisted).unwrap()).unwrap();
    let held = game.snapshot();
    let lots = held.state().mana_source_lots(A).unwrap();
    assert_eq!(lots.len(), 2);
    let mut one_green = [0; 6];
    one_green[ManaColor::Green.index()] = 1;
    for (source, snow) in [(hosted_land, true), (rider, false)] {
        let lot = lots.iter().find(|lot| lot.source == source).unwrap();
        assert_eq!((lot.bundle, lot.snow), (one_green, snow));
    }
    submit_offer(
        &mut game,
        Action::Cast {
            source: card_ref(&coldsteel),
            ability: spell(&coldsteel),
        },
        Selection::default(),
    );
    assert!(
        game.snapshot()
            .state()
            .mana_source_lots(A)
            .unwrap()
            .is_empty()
    );
    resolve(&mut game);
    submit_offer(
        &mut game,
        Action::Choose,
        Selection {
            choices: vec![ChoiceInput {
                slot: "entry_color".into(),
                values: vec![ChoiceValue::Option { id: "U".into() }],
            }],
        },
    );
    let final_state = game.snapshot();
    let heart = final_state.state().card(card_ref(&coldsteel).id).unwrap();
    assert_eq!((heart.zone, heart.tapped), (Zone::Battlefield, true));
    assert_eq!(
        final_state.state().chosen_color(heart.reference()),
        Some(ManaColor::Blue)
    );
}

#[test]
fn live_token_selector_does_not_claim_token_status_in_old_receipts() {
    use crate::game::artifacts::{TokenDefinition, fixture_catalog_with_tokens};

    let mut definitions = witness_cards();
    let parent = definitions
        .iter_mut()
        .find(|card| card.id == GROWTH)
        .unwrap();
    let parent_ability = parent.abilities[0].id.clone();
    let token_id = format!("token:{parent_ability}:0");
    parent.abilities[0].targets.clear();
    parent.abilities[0].instructions = vec![Operation::CreateToken {
        count: 1,
        token: token_id.clone(),
        recipient: None,
        tapped: false,
        attacking: false,
        cleanup: None,
    }];
    let definition = TokenDefinition {
        id: token_id.clone(),
        parent_card: GROWTH.into(),
        parent_ability,
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Bear".into(),
        card_types: vec![CardType::Creature],
        subtypes: vec!["bear".into()],
        colors: vec![ManaColor::Green],
        power: Some(2),
        toughness: Some(2),
        keywords: Vec::new(),
        abilities: Vec::new(),
        legendary: false,
    };
    let catalog = fixture_catalog_with_tokens(definitions, vec![definition]).unwrap();
    let mut state = State::from_fixture(&catalog, fixture()).unwrap();
    let token = state.create_token(token_id, A).unwrap();
    let query = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        token: Some(true),
        ..ObjectPredicate::default()
    };
    let context = MatchContext {
        controller: A,
        source: None,
    };
    assert_eq!(
        select_battlefield(&state, &catalog, &query, context).unwrap(),
        [token]
    );
    let live_facts = current_characteristics(&state, &catalog, token)
        .unwrap()
        .unwrap();
    let receipt: CharacteristicFacts =
        serde_json::from_value(serde_json::to_value(live_facts).unwrap()).unwrap();
    for token in [true, false] {
        let cannot_read = ObjectPredicate {
            token: Some(token),
            ..query.clone()
        };
        assert!(!matches(&receipt, &cannot_read, context));
    }
}

#[test]
fn name_group_counts_early_land_names_for_only_the_bound_controller() {
    let mut cards = witness_cards();
    let mut grove = cards.iter().find(|row| row.id == FOREST).unwrap().clone();
    grove.id = "d5cf9de8-aab0-490f-8791-7acdc5af3b46".into();
    grove.name = "Testing Grove".into();
    grove.abilities[0].id = format!("{}:fixture:mana", grove.id);
    let another_name = grove.id.clone();
    cards.push(grove);
    let catalog = fixture_catalog(cards).unwrap();
    let mut setup = fixture();
    setup.cards.retain(|card| card.definition != FOREST);
    setup.cards.extend(
        [
            (FOREST, A),
            (FOREST, A),
            (FOREST, A),
            (FOREST, B),
            (another_name.as_str(), A),
        ]
        .into_iter()
        .map(|(definition, owner)| FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        }),
    );
    let mut state = State::from_fixture(&catalog, setup).unwrap();
    let source = permanent(&state, ANTHEM);
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Land],
            ..ObjectPredicate::default()
        },
        reduction: QueryReduction::MaximumNameCount,
    };
    let condition = PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity: quantity.clone(),
        minimum: 3,
    };
    let context = MatchContext {
        controller: A,
        source: Some(source),
    };
    assert_eq!(
        read_quantity(&state, &catalog, &quantity, context, ReadStage::Complete).unwrap(),
        Some(3)
    );
    assert!(public_condition_holds(&state, &catalog, &condition, context, None).unwrap());
    let a_forest = permanent(&state, FOREST);
    state.change_control(a_forest, B).unwrap();
    assert!(!public_condition_holds(&state, &catalog, &condition, context, None).unwrap());
    assert!(
        !public_condition_holds(
            &state,
            &catalog,
            &condition,
            MatchContext {
                controller: B,
                ..context
            },
            None
        )
        .unwrap()
    );
}

#[test]
fn complete_keyword_selector_observes_live_grants_and_cleanup() {
    let (catalog, mut state) = setup();
    let bears = permanent(&state, BEARS);
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        keywords_all: vec![Keyword::Defender],
        ..ObjectPredicate::default()
    };
    let context = MatchContext {
        controller: A,
        source: None,
    };
    assert!(
        select_battlefield(&state, &catalog, &predicate, context)
            .unwrap()
            .is_empty()
    );
    add_until_end_of_turn(
        &mut state,
        &catalog,
        bears,
        Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: vec![Keyword::Defender],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
    )
    .unwrap();
    let facts = current_characteristics(&state, &catalog, bears)
        .unwrap()
        .unwrap();
    assert!(matches(&facts, &predicate, context));
    assert_eq!(
        select_battlefield(&state, &catalog, &predicate, context).unwrap(),
        [bears]
    );
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: predicate.clone(),
        reduction: QueryReduction::Count,
    };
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
    assert_eq!(
        read_quantity(&state, &catalog, &quantity, context, ReadStage::Complete).unwrap(),
        Some(1)
    );
    expire_end_of_turn(&mut state);
    assert!(
        select_battlefield(&state, &catalog, &predicate, context)
            .unwrap()
            .is_empty()
    );
}

#[test]
fn devotion_counts_only_mana_symbols_of_the_current_controllers_permanents() {
    let (catalog, mut state) = setup();
    let bears = permanent(&state, BEARS);
    let forest = permanent(&state, FOREST);
    let green_devotion = QueryQuantity {
        domain: QueryDomain::ControllerDevotion(ManaColor::Green),
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        },
        reduction: QueryReduction::Count,
    };
    assert!(green_devotion.requires_v6());
    let read = |state: &State, seat| {
        read_quantity(
            state,
            &catalog,
            &green_devotion,
            MatchContext {
                controller: seat,
                source: None,
            },
            ReadStage::StablePublic,
        )
        .unwrap()
    };
    assert_eq!((read(&state, A), read(&state, B)), (Some(1), Some(0)));
    state.change_control(forest, B).unwrap();
    assert_eq!((read(&state, A), read(&state, B)), (Some(1), Some(0)));
    state.change_control(bears, B).unwrap();
    assert_eq!((read(&state, A), read(&state, B)), (Some(0), Some(1)));
    let mut invalid = green_devotion;
    invalid.domain = QueryDomain::ControllerDevotion(ManaColor::Colorless);
    assert_eq!(
        invalid.validate().unwrap_err().code,
        ErrorCode::UnsupportedCapability
    );
}

#[test]
fn alternative_permanent_forms_share_a_complete_effective_keyword_read() {
    let (catalog, mut state) = setup();
    let bears = permanent(&state, BEARS);
    let drake = permanent(&state, DRAKE);
    let enchantment = permanent(&state, ANTHEM);
    let alternatives = [
        CardType::Artifact,
        CardType::Creature,
        CardType::Enchantment,
    ]
    .map(|kind| ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![kind],
        keywords_all: if kind == CardType::Creature {
            vec![Keyword::Flying]
        } else {
            Vec::new()
        },
        ..ObjectPredicate::default()
    });
    let context = MatchContext {
        controller: A,
        source: None,
    };
    let matched = |state: &State, target| {
        matches_any(
            &current_characteristics(state, &catalog, target)
                .unwrap()
                .unwrap(),
            &alternatives,
            context,
        )
    };
    assert!(!matched(&state, bears));
    assert!(matched(&state, drake));
    assert!(matched(&state, enchantment));
    add_until_end_of_turn(
        &mut state,
        &catalog,
        bears,
        Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: vec![Keyword::Flying],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
    )
    .unwrap();
    assert!(matched(&state, bears));
    expire_end_of_turn(&mut state);
    assert!(!matched(&state, bears));
}

#[test]
#[ignore = "requires the reviewed V6 Soulbond pack in NP_NATIVE_SOULBOND_PACK_V6"]
fn native_real_soulbond_uses_exact_entry_and_expires_with_its_pair() {
    use serde_json::json;

    const FAMILIAR: &str = "6a5b1cd4-e597-4122-8fc7-4dce241d7c01";
    const ISLAND: &str = "b2c6aa39-2d2a-459c-a555-fb48ba993373";
    const UNSUMMON: &str = "837182db-1bf3-4a2c-bd01-1af9d9873561";

    let pack = std::env::var_os("NP_NATIVE_SOULBOND_PACK_V6").expect("reviewed Soulbond pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(pack).unwrap()).unwrap());
    assert_eq!(catalog.card(FAMILIAR).unwrap().name, "Druid's Familiar");
    let make_card = |definition: &str, owner, zone| FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let spell = |definition: &str| catalog.card(definition).unwrap().spell_ability().unwrap().id.clone();
    let resolve = |game: &mut Game| {
        submit_offer(game, Action::Pass, Selection::default());
        submit_offer(game, Action::Pass, Selection::default());
    };
    let pay = |game: &mut Game, source, definition, color| {
        submit_offer(
            game,
            Action::Activate { source, ability: mana_ability(&catalog, definition, color) },
            Selection::default(),
        );
    };
    let selection = |value| Selection {
        choices: vec![ChoiceInput {
            slot: "soulbond_partner".into(),
            values: vec![value],
        }],
    };
    let choose_object = |object| ChoiceValue::Target { target: Target::Object { object } };
    let snapshot_book = |snapshot: &Snapshot| {
        let encoded = serde_json::to_value(snapshot).unwrap();
        let mut selected = serde_json::Map::new();
        if let Some(book) = encoded["state"].get("soulbond_pairs") {
            selected.insert("soulbond_pairs".into(), book.clone());
        }
        selected
    };
    let mut raw = serde_json::Map::new();

    for own_entry in [true, false] {
        let mut start = fixture();
        let entrant = if own_entry { FAMILIAR } else { BEARS };
        start.cards = vec![
            make_card(FAMILIAR, A, if own_entry { Zone::Hand } else { Zone::Battlefield }),
            make_card(BEARS, A, Zone::Battlefield),
            make_card(BEARS, B, Zone::Battlefield),
            make_card(ISLAND, A, Zone::Battlefield),
            make_card(UNSUMMON, A, Zone::Hand),
            make_card(FOREST, A, Zone::Library),
            make_card(FOREST, B, Zone::Library),
        ];
        if !own_entry {
            start.cards.push(make_card(BEARS, A, Zone::Hand));
        }
        start.cards.extend((0..4).map(|_| make_card(FOREST, A, Zone::Battlefield)));
        start.config.auto_pass_empty_priority = Some(false);
        let mut game = Game::from_checked_fixture(catalog.clone(), start).unwrap();
        let initial = game.snapshot();
        let lookup = |definition: &str, owner, zone| {
            initial.state().cards().find(|card| {
                card.definition == definition && card.owner == owner && card.zone == zone
            }).unwrap().reference()
        };
        let entrant_in_hand = lookup(entrant, A, Zone::Hand);
        let ready_bear = lookup(BEARS, A, Zone::Battlefield);
        let opponent = lookup(BEARS, B, Zone::Battlefield);
        let before = initial.state().soulbond_pairs();
        assert!(before.is_empty());
        assert!(!snapshot_book(&initial).contains_key("soulbond_pairs"));
        for land in initial.state().battlefield().filter(|card| card.definition == FOREST)
            .take(if own_entry { 4 } else { 2 })
        {
            pay(&mut game, land.reference(), FOREST, ManaColor::Green);
        }
        submit_offer(
            &mut game,
            Action::Cast { source: entrant_in_hand, ability: spell(entrant) },
            Selection::default(),
        );
        resolve(&mut game);
        resolve(&mut game);

        let held = game.snapshot();
        let in_play = held.state().card(entrant_in_hand.id).unwrap();
        assert_eq!(in_play.zone, Zone::Battlefield);
        assert_ne!(in_play.reference(), entrant_in_hand);
        let source = if own_entry { in_play.reference() } else { lookup(FAMILIAR, A, Zone::Battlefield) };
        let partner = if own_entry { ready_bear } else { in_play.reference() };
        assert!(held.state().soulbond_pairs().is_empty());
        assert_eq!(stats(held.state(), &catalog, source), (2, 2));
        assert_eq!(stats(held.state(), &catalog, partner), (2, 2));
        let hidden = game.observe(Viewer::Seat(B)).unwrap().decision.is_none();
        assert!(hidden);
        let held_bytes = serde_json::to_vec(&held).unwrap();
        game = Game::restore(catalog.clone(), serde_json::from_slice(&held_bytes).unwrap()).unwrap();

        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let [slot] = offer.choices.as_slice() else { panic!("soulbond requires one choice slot") };
        let select = choose_object(partner);
        let decline = ChoiceValue::Option { id: "decline".into() };
        assert_eq!((slot.id.as_str(), slot.min, slot.max), ("soulbond_partner", 1, 1));
        assert_eq!(slot.options.len(), 2);
        assert!(slot.options.contains(&select));
        assert!(slot.options.contains(&decline));
        let answer = |pilot, value| Command {
            pilot,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: selection(value),
        };
        let mut declined_game = Game::restore(catalog.clone(), serde_json::from_slice(&held_bytes).unwrap()).unwrap();
        submit_offer(&mut declined_game, Action::Choose, selection(decline));
        assert!(declined_game.trusted_state().soulbond_pairs().is_empty());

        let rejection = game.submit(&answer(A, choose_object(opponent))).unwrap_err();
        assert_eq!(rejection.code, ErrorCode::InvalidSelection);
        let after_rejection = game.snapshot();
        assert_eq!(serde_json::to_vec(&after_rejection).unwrap(), held_bytes);
        assert_eq!(game.submit(&answer(B, select.clone())).unwrap_err().code, ErrorCode::ForeignPilot);
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), held_bytes);

        submit_offer(&mut game, Action::Choose, selection(select));
        let paired = game.snapshot();
        let [pair] = paired.state().soulbond_pairs() else { panic!("one committed pair required") };
        assert_eq!(pair.controller, A);
        assert_eq!(pair.partner(source), Some(partner));
        assert_eq!(pair.partner(partner), Some(source));
        assert_eq!(stats(paired.state(), &catalog, source), (4, 4));
        assert_eq!(stats(paired.state(), &catalog, partner), (4, 4));
        assert_eq!(stats(paired.state(), &catalog, opponent), (2, 2));
        if !own_entry {
            assert_eq!(stats(paired.state(), &catalog, ready_bear), (2, 2));
        }
        let paired_bytes = serde_json::to_vec(&paired).unwrap();
        game = Game::restore(catalog.clone(), serde_json::from_slice(&paired_bytes).unwrap()).unwrap();
        let restored = game.snapshot();
        assert_eq!(restored.state().soulbond_pairs(), [*pair]);
        assert_eq!(stats(restored.state(), &catalog, partner), (4, 4));

        let island = lookup(ISLAND, A, Zone::Battlefield);
        let bounce = lookup(UNSUMMON, A, Zone::Hand);
        pay(&mut game, island, ISLAND, ManaColor::Blue);
        cast_at_object(&mut game, bounce, spell(UNSUMMON), source);
        resolve(&mut game);
        let departed = game.snapshot();
        assert!(departed.state().soulbond_pairs().is_empty());
        assert_eq!(snapshot_book(&departed).get("soulbond_pairs"), Some(&json!([])));
        let mut invalid = serde_json::to_value(&paired).unwrap();
        invalid["state"]["soulbond_pairs"] = serde_json::Value::Null;
        let rejects_null = serde_json::from_value::<Snapshot>(invalid).is_err();
        assert!(rejects_null);
        assert_eq!(departed.state().card(source.id).unwrap().zone, Zone::Hand);
        assert!(departed.state().object(source).is_err());
        assert_eq!(stats(departed.state(), &catalog, partner), (2, 2));

        raw.insert(
            if own_entry { "own_entry".into() } else { "other_entry".into() },
            json!({
                "before": { "pairs": before, "checkpoint": snapshot_book(&initial) },
                "pending": { "pairs": held.state().soulbond_pairs(), "hidden_from_opponent": hidden },
                "declined": { "pairs": declined_game.trusted_state().soulbond_pairs() },
                "refused": { "error": rejection.code, "pairs": after_rejection.state().soulbond_pairs() },
                "paired": { "pairs": paired.state().soulbond_pairs(), "partner_stats": stats(paired.state(), &catalog, partner) },
                "restored": { "pairs": restored.state().soulbond_pairs(), "checkpoint": snapshot_book(&restored), "partner_stats": stats(restored.state(), &catalog, partner) },
                "departed": { "pairs": departed.state().soulbond_pairs(), "checkpoint": snapshot_book(&departed), "partner_stats": stats(departed.state(), &catalog, partner) },
                "rejects_null": rejects_null,
            }),
        );
    }

    if let Some(directory) = std::env::var_os("NP_NATIVE_FIELD_RECEIPT_DIR") {
        let receipt = std::path::PathBuf::from(directory).join("layers-soulbond.json");
        std::fs::write(receipt, serde_json::to_vec_pretty(&raw).unwrap()).unwrap();
    }
}

#[test]
fn cr613_layer_ordering_combines_types_keywords_counters_and_pt_modifiers() {
    use np_rules_layers::forms::{apply_type_add, apply_type_set};
    use np_rules_layers::keyword_order::{KeywordEdit, StampedKeywordEdit, apply_keyword_edits};
    use crate::game::artifacts::protection::ProtectionQuality;

    // Layer 4: type replacement then type addition (deduplicated).
    let mut types = vec![CardType::Artifact];
    apply_type_set(&mut types, &[CardType::Creature, CardType::Artifact]);
    apply_type_add(&mut types, &[CardType::Enchantment, CardType::Creature]);
    assert_eq!(
        types,
        vec![CardType::Creature, CardType::Artifact, CardType::Enchantment]
    );

    // Layer 6: timestamp-ordered keyword grants, defensive removal, and color protection removal.
    let mut keywords = vec![Keyword::Flying, Keyword::Hexproof];
    let mut edits = [
        StampedKeywordEdit {
            timestamp: 10,
            edit: KeywordEdit::GrantOne(Keyword::Indestructible),
        },
        StampedKeywordEdit {
            timestamp: 20,
            edit: KeywordEdit::RemoveDefensiveFamilies,
        },
        StampedKeywordEdit {
            timestamp: 30,
            edit: KeywordEdit::GrantOne(Keyword::Shroud),
        },
    ];
    apply_keyword_edits(&mut keywords, &mut edits);
    assert_eq!(keywords, vec![Keyword::Flying, Keyword::Shroud]);

    let mut protection = vec![
        ProtectionQuality::Color(ManaColor::Red),
        ProtectionQuality::Color(ManaColor::Blue),
    ];
    remove_color_protection(&mut protection, ManaColor::Red).unwrap();
    assert_eq!(protection, vec![ProtectionQuality::Color(ManaColor::Blue)]);
    assert!(remove_color_protection(&mut protection, ManaColor::Colorless).is_err());

    // Layer 7: anthem (static) + counter (+1/+1) + temporary modifier (+3/+3) on Grizzly Bears.
    let (catalog, mut state) = setup();
    let bears = permanent(&state, BEARS);
    assert_eq!(stats(&state, &catalog, bears), (3, 3));
    state.add_counters(bears, "+1/+1", 2).unwrap();
    assert_eq!(stats(&state, &catalog, bears), (5, 5));
    add_until_end_of_turn(
        &mut state,
        &catalog,
        bears,
        Modifier {
            granted_abilities: Vec::new(),
            power: 3,
            toughness: 3,
            keywords: vec![Keyword::Trample],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
    )
    .unwrap();
    let final_bears = effective_creature(&state, &catalog, bears).unwrap().unwrap();
    assert_eq!((final_bears.power, final_bears.toughness), (8, 8));
    assert!(final_bears.has_keyword(Keyword::Trample));
}

#[test]
fn order_layer_effects_breaks_dependency_cycles_by_timestamp() {
    use np_rules_layers::modifiers::order_layer_effects;

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    struct Item {
        id: &'static str,
        ts: u64,
    }

    // Dependency chain: A(ts=1) depends on B(ts=2) depends on C(ts=3) => [C, B, A].
    let mut chain = [
        Item { id: "A", ts: 1 },
        Item { id: "B", ts: 2 },
        Item { id: "C", ts: 3 },
    ];
    order_layer_effects(&mut chain, |item| item.ts, |a, b| {
        (a.id, b.id) == ("A", "B") || (a.id, b.id) == ("B", "C")
    });
    assert_eq!(chain.map(|item| item.id), ["C", "B", "A"]);

    // Cycle A(ts=2) <-> B(ts=1), plus C(ts=0) depending on A => cycle breaks by timestamp: [B, A, C].
    let mut cycle = [
        Item { id: "C", ts: 0 },
        Item { id: "A", ts: 2 },
        Item { id: "B", ts: 1 },
    ];
    order_layer_effects(&mut cycle, |item| item.ts, |a, b| {
        matches!((a.id, b.id), ("A", "B") | ("B", "A") | ("C", "A"))
    });
    assert_eq!(cycle.map(|item| item.id), ["B", "A", "C"]);
}

#[test]
fn counter_absence_predicate_tracks_live_counter_placement_and_removal() {
    let (catalog, mut state) = setup();
    let bears = permanent(&state, BEARS);
    let drake = permanent(&state, DRAKE);
    let without_finality = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        counter_absence: Some("finality".into()),
        ..ObjectPredicate::default()
    };
    let context = MatchContext {
        controller: A,
        source: None,
    };
    assert_eq!(
        select_battlefield(&state, &catalog, &without_finality, context).unwrap(),
        vec![bears, drake]
    );

    state.add_counters(bears, "finality", 1).unwrap();
    assert_eq!(
        select_battlefield(&state, &catalog, &without_finality, context).unwrap(),
        vec![drake]
    );
    state.add_counters(bears, "+1/+1", 1).unwrap();
    assert_eq!(
        select_battlefield(&state, &catalog, &without_finality, context).unwrap(),
        vec![drake]
    );

    // Clear finality counter; Bears qualifies again.
    state
        .object_mut(bears)
        .unwrap()
        .counters
        .remove("finality");
    assert_eq!(
        select_battlefield(&state, &catalog, &without_finality, context).unwrap(),
        vec![bears, drake]
    );
}

#[test]
fn mana_value_reads_printed_lands_face_down_and_filters() {
    use super::predicates::mana_value_of;
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::object_predicate::ManaValueFilter;
    use crate::game::rules_profile::RulesProfile;
    use crate::game::state::FaceDownForm;

    let catalog = fixture_catalog_v6(witness_cards()).unwrap();
    let state = State::from_fixture(
        &catalog,
        Fixture {
            config: GameConfig {
                rules_profile: RulesProfile::for_catalog_schema(6),
                ..GameConfig::default()
            },
            ..fixture()
        },
    )
    .unwrap();
    let anthem = permanent(&state, ANTHEM);
    let bears = permanent(&state, BEARS);
    let forest = permanent(&state, FOREST);

    assert_eq!(printed_mana_value(catalog.card(ANTHEM).unwrap()), 3);
    assert_eq!(printed_mana_value(catalog.card(BEARS).unwrap()), 2);
    assert_eq!(printed_mana_value(catalog.card(FOREST).unwrap()), 0);
    assert_eq!(mana_value_of(&state, &catalog, anthem).unwrap(), Some(3));
    assert_eq!(mana_value_of(&state, &catalog, bears).unwrap(), Some(2));
    assert_eq!(mana_value_of(&state, &catalog, forest).unwrap(), Some(0));

    // Face-down permanents have mana value 0 (CR 708.2).
    let mut face_down_fixture = fixture();
    face_down_fixture.config = GameConfig {
        rules_profile: RulesProfile::for_catalog_schema(6),
        ..GameConfig::default()
    };
    face_down_fixture.cards = vec![FixtureCard {
        definition: ANTHEM.into(),
        owner: A,
        controller: A,
        zone: Zone::Hand,
        tapped: false,
        commander: false,
    }];
    let mut face_down_state = State::from_fixture(&catalog, face_down_fixture).unwrap();
    let hand_anthem = face_down_state
        .cards()
        .find(|card| card.definition == ANTHEM)
        .unwrap()
        .reference();
    let fresh_anthem = face_down_state
        .move_object(hand_anthem, Zone::Battlefield, Some(A))
        .unwrap();
    face_down_state
        .install_face_down_form(
            &catalog,
            fresh_anthem,
            FaceDownForm::Morph,
            Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
        )
        .unwrap();
    assert_eq!(
        mana_value_of(&face_down_state, &catalog, fresh_anthem).unwrap(),
        Some(0)
    );

    assert!(ManaValueFilter::Equal(2).matches(2));
    assert!(!ManaValueFilter::Equal(2).matches(3));
    assert!(ManaValueFilter::AtMost(2).matches(2));
    assert!(!ManaValueFilter::AtMost(2).matches(3));
    assert!(ManaValueFilter::AtLeast(3).matches(3));
    assert!(!ManaValueFilter::AtLeast(3).matches(2));
}

#[test]
fn face_down_presets_grant_ward_two_only_on_disguise_and_cloak() {
    use crate::game::state::FaceDownForm;

    let cases = [
        (FaceDownPreset::Manifest2x2, FaceDownForm::Manifest, false),
        (FaceDownPreset::Morph2x2, FaceDownForm::Morph, false),
        (FaceDownPreset::Disguise2x2Ward2, FaceDownForm::Disguise, true),
        (FaceDownPreset::Cloak2x2Ward2, FaceDownForm::Cloak, true),
        (FaceDownPreset::Megamorph2x2, FaceDownForm::Megamorph, false),
    ];

    for (preset, expected_form, expects_ward) in cases {
        assert_eq!(preset.face_down_form(), expected_form);
        let values = FaceDownValues::from_preset(preset);
        assert_eq!(values, FaceDownValues::from_face_down_form(expected_form));
        assert_eq!(values.power, 2);
        assert_eq!(values.toughness, 2);
        assert_eq!(values.card_types, vec![CardType::Creature]);
        assert!(values.subtypes.is_empty());
        assert!(values.colors.is_empty());
        assert_eq!(values.grants_ward_two(), expects_ward);

        let mut snapshot = TextBoxSnapshot {
            name: "Original Name".into(),
            mana_value: Some(5),
            abilities: vec!["Flying".into()],
            power: Some(5),
            toughness: Some(5),
            ..TextBoxSnapshot::default()
        };
        values.apply_to_snapshot(&mut snapshot).unwrap();
        assert_eq!(snapshot.name, "");
        assert_eq!(snapshot.mana_value, Some(0));
        assert_eq!((snapshot.power, snapshot.toughness), (Some(2), Some(2)));
        assert_eq!(
            snapshot.abilities,
            if expects_ward {
                vec!["Ward {2}".to_owned()]
            } else {
                Vec::<String>::new()
            }
        );

        if expects_ward {
            let mut labels = snapshot.abilities.clone();
            assert!(is_defensive_keyword_label(&labels[0]));
            remove_defensive_ability_labels(&mut labels);
            assert!(labels.is_empty());
        }
    }
}

#[test]
fn unlimited_hand_size_overrides_fixed_deltas_and_floors_and_tracks_presence() {
    use np_rules_layers::hand_limit::HandLimit;
    let hand_limit = |state: &State, catalog: &Catalog, seat: SeatId| {
        np_rules_layers::hand_limit::hand_limit(&super::runtime_host::RuntimeLayerHost, state, catalog, seat)
    };
    use crate::game::artifacts::fixture_catalog_v6;

    const TOWER: &str = "30000000-0000-0000-0000-000000000001";
    let mut tower = card(
        TOWER,
        "Reliquary Tower",
        CardType::Land,
        ManaColor::Colorless,
        0,
        0,
    );
    tower.mana_cost = None;
    tower.abilities = vec![
        AbilityDefinition {
            id: format!("{TOWER}:fixture:mana"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::Colorless),
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
        AbilityDefinition {
            id: format!("{TOWER}:fixture:unlimited"),
            kind: AbilityKind::UnlimitedHandSize,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
    ];
    let catalog = fixture_catalog_v6(vec![tower]).unwrap();
    let mut game_fixture = fixture();
    game_fixture.cards = vec![FixtureCard {
        definition: TOWER.into(),
        owner: A,
        controller: A,
        zone: Zone::Battlefield,
        tapped: false,
        commander: false,
    }];
    let mut state = State::from_fixture(&catalog, game_fixture).unwrap();
    let tower_ref = permanent(&state, TOWER);

    assert_eq!(hand_limit(&state, &catalog, A).unwrap(), HandLimit::Unlimited);
    assert_eq!(
        hand_limit(&state, &catalog, B).unwrap(),
        HandLimit::Limited(state.player(B).unwrap().max_hand_size)
    );
    assert_eq!(
        np_rules_layers::hand_limit::hand_limit_with_modifiers(&super::runtime_host::RuntimeLayerHost, &state, &catalog, A, Some(0), &[-10], &[0])
            .unwrap(),
        HandLimit::Unlimited
    );
    assert_eq!(
        np_rules_layers::hand_limit::hand_limit_with_modifiers(&super::runtime_host::RuntimeLayerHost, &state, &catalog, B, Some(5), &[-3], &[4])
            .unwrap(),
        HandLimit::Limited(4)
    );

    // Leaving the battlefield restores the standard hand limit.
    state.move_object(tower_ref, Zone::Graveyard, None).unwrap();
    assert_eq!(
        hand_limit(&state, &catalog, A).unwrap(),
        HandLimit::Limited(state.player(A).unwrap().max_hand_size)
    );
}

#[test]
fn world_devoid_changeling_kindred_and_sweep2_qualifiers_evaluate_in_cr613_order() {
    use crate::game::artifacts::continuous::{
        AttachedFormChange, GrantedAbility, HexproofQuality, LevelerBand, LevelerBands,
        RecipientQuantityKind, RecipientQuantityModifier,
    };
    use crate::game::artifacts::object_predicate::KindredTypeFilter;
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::rules_profile::RulesProfile;
    use crate::game::state::FaceDownForm;

    let mut world_card = card(
        "90000000-0000-0000-0000-000000000001",
        "World Enchantment",
        CardType::Enchantment,
        ManaColor::Green,
        1,
        1,
    );
    world_card.world = true;

    let mut devoid_card = card(
        "90000000-0000-0000-0000-000000000002",
        "Eldrazi Drone",
        CardType::Creature,
        ManaColor::Red,
        1,
        1,
    );
    devoid_card.power = Some(2);
    devoid_card.toughness = Some(2);
    devoid_card.keywords = vec![Keyword::Devoid];

    let mut changeling_kindred = card(
        "90000000-0000-0000-0000-000000000003",
        "Shapeshifter Kindred",
        CardType::Kindred,
        ManaColor::Blue,
        2,
        1,
    );
    changeling_kindred.card_types.push(CardType::Artifact);
    changeling_kindred.keywords = vec![Keyword::Changeling];

    let mut leveler = card(
        "90000000-0000-0000-0000-000000000004",
        "Leveler Fixture",
        CardType::Creature,
        ManaColor::White,
        1,
        1,
    );
    leveler.power = Some(1);
    leveler.toughness = Some(1);
    leveler.subtypes = vec!["human".into()];
    leveler.abilities.push(AbilityDefinition {
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        id: format!("{}:leveler:bands", leveler.id),
        kind: AbilityKind::QualifiedContinuous {
            modifier: QualifiedContinuousModifier {
                control_change: None,
                base: ContinuousModifier {
                    recipients: RecipientBinding::SourceObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                },
                condition: None,
                quantity: None,
                exclude_recipient_from_quantity: false,
                recipient_quantity: None,
                protection: Vec::new(),
                declaration_rules: Vec::new(),
                form: None,
                form_changes: Vec::new(),
                hexproof_from: Vec::new(),
                hexproof_from_qualities: Vec::new(),
                granted_abilities: Vec::new(),
                all_creature_types: false,
                leveler_bands: Some(LevelerBands {
                    bands: [
                        LevelerBand {
                            minimum_level: 1,
                            maximum_level: Some(3),
                            power: 3,
                            toughness: 3,
                            keywords: Vec::new(),
                            semantic_keys: Vec::new(),
                        },
                        LevelerBand {
                            minimum_level: 4,
                            maximum_level: None,
                            power: 6,
                            toughness: 6,
                            keywords: vec![Keyword::Flying, Keyword::Vigilance],
                            semantic_keys: Vec::new(),
                        },
                    ],
                }),
                station_symbols: None,
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    });

    let mut qualifier_anthem = card(
        "90000000-0000-0000-0000-000000000005",
        "Qualifier Anthem",
        CardType::Enchantment,
        ManaColor::Green,
        2,
        1,
    );
    qualifier_anthem.abilities.push(AbilityDefinition {
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        id: format!("{}:anthem:qualifiers", qualifier_anthem.id),
        kind: AbilityKind::QualifiedContinuous {
            modifier: QualifiedContinuousModifier {
                control_change: None,
                base: ContinuousModifier {
                    recipients: RecipientBinding::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                },
                condition: None,
                quantity: None,
                exclude_recipient_from_quantity: false,
                recipient_quantity: Some(RecipientQuantityModifier {
                    kind: RecipientQuantityKind::ManaSymbols {
                        color: ManaColor::Red,
                    },
                    maximum: None,
                    power_per: 1,
                    toughness_per: 1,
                }),
                protection: Vec::new(),
                declaration_rules: Vec::new(),
                form: None,
                form_changes: Vec::new(),
                hexproof_from: Vec::new(),
                hexproof_from_qualities: vec![
                    HexproofQuality::Color {
                        color: ManaColor::Black,
                    },
                    HexproofQuality::Colorless,
                ],
                granted_abilities: vec![
                    GrantedAbility::Flash,
                    GrantedAbility::WardGeneric { mana_cost: 2 },
                ],
                all_creature_types: false,
                leveler_bands: None,
                station_symbols: None,
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    });

    let mut form_equipment = card(
        "90000000-0000-0000-0000-000000000006",
        "Form Equipment",
        CardType::Artifact,
        ManaColor::Blue,
        1,
        1,
    );
    form_equipment.subtypes = vec!["equipment".into()];
    form_equipment.abilities.extend([
        AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            id: format!("{}:equipment:forms", form_equipment.id),
            kind: AbilityKind::QualifiedContinuous {
                modifier: QualifiedContinuousModifier {
                    control_change: None,
                    base: ContinuousModifier {
                        recipients: RecipientBinding::AttachedObject {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                        },
                        modifier: Modifier {
                            granted_abilities: Vec::new(),
                            power: 0,
                            toughness: 0,
                            keywords: Vec::new(),
                            remove_keywords: Vec::new(),
                            protection: Vec::new(),
                        },
                    },
                    condition: None,
                    quantity: None,
                    exclude_recipient_from_quantity: false,
                    recipient_quantity: None,
                    protection: Vec::new(),
                    declaration_rules: Vec::new(),
                    form: None,
                    form_changes: vec![
                        AttachedFormChange::AddColor {
                            color: ManaColor::Blue,
                        },
                        AttachedFormChange::RemoveKeywords {
                            keywords: vec![Keyword::Flying],
                        },
                    ],
                    hexproof_from: Vec::new(),
                    hexproof_from_qualities: Vec::new(),
                    granted_abilities: Vec::new(),
                    all_creature_types: false,
                    leveler_bands: None,
                    station_symbols: None,
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        },
        AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            id: format!("{}:fixture:equip", form_equipment.id),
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
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            targets: vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }],
            instructions: vec![Operation::AttachSource { target: 0 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        },
    ]);

    let catalog = fixture_catalog_v6(vec![
        world_card.clone(),
        devoid_card.clone(),
        changeling_kindred.clone(),
        leveler.clone(),
        qualifier_anthem.clone(),
        form_equipment.clone(),
    ])
    .unwrap();

    let mut state = State::from_fixture(
        &catalog,
        Fixture {
            config: GameConfig {
                rules_profile: RulesProfile::for_catalog_schema(6),
                ..GameConfig::default()
            },
            cards: vec![
                FixtureCard {
                    definition: world_card.id.clone(),
                    owner: A,
                    controller: A,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: devoid_card.id.clone(),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: changeling_kindred.id.clone(),
                    owner: A,
                    controller: A,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: changeling_kindred.id.clone(),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: leveler.id.clone(),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: qualifier_anthem.id.clone(),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: form_equipment.id.clone(),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
            ..fixture()
        },
    )
    .unwrap();

    let world_hand_ref = state
        .cards()
        .find(|card| card.definition == world_card.id && card.zone == Zone::Hand)
        .unwrap()
        .reference();
    let world_ref = state
        .move_object(world_hand_ref, Zone::Battlefield, Some(A))
        .unwrap();
    let devoid_ref = permanent(&state, &devoid_card.id);
    let kindred_ref = permanent(&state, &changeling_kindred.id);
    let leveler_ref = permanent(&state, &leveler.id);
    let form_ref = permanent(&state, &form_equipment.id);

    // CharacteristicFacts carries `world` for printed and clears it for face-down.
    assert!(current_characteristics(&state, &catalog, world_ref).unwrap().unwrap().world);
    state
        .install_face_down_form(
            &catalog,
            world_ref,
            FaceDownForm::Morph,
            Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
        )
        .unwrap();
    assert!(!current_characteristics(&state, &catalog, world_ref).unwrap().unwrap().world);

    // Devoid is colorless even with a red mana cost; RecipientQuantity::ManaSymbols still sees {R}.
    let devoid_facts = current_characteristics(&state, &catalog, devoid_ref)
        .unwrap()
        .unwrap();
    assert!(devoid_facts.colors.is_empty());
    assert_eq!((devoid_facts.power, devoid_facts.toughness), (Some(3), Some(3)));
    assert!(devoid_facts.has_keyword(Keyword::Flash));
    assert!(devoid_facts.has_keyword(Keyword::Ward));
    assert_eq!(devoid_facts.hexproof_from, vec![ManaColor::Black]);

    // Kindred + Artifact counts as 2 distinct types toward Delirium and matches KindredTypeFilter + Changeling creature types only.
    assert_eq!(count_graveyard_distinct_types(&state, &catalog, A).unwrap(), Some(2));
    let ctx = MatchContext {
        controller: A,
        source: None,
    };
    let kindred_elf = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        kindred: KindredTypeFilter {
            required: true,
            ..KindredTypeFilter::default()
        },
        subtypes_any: vec!["elf".into()],
        ..ObjectPredicate::default()
    };
    let kindred_equipment = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        kindred: KindredTypeFilter {
            required: true,
            ..KindredTypeFilter::default()
        },
        subtypes_any: vec!["equipment".into()],
        ..ObjectPredicate::default()
    };
    assert_eq!(select_battlefield(&state, &catalog, &kindred_elf, ctx).unwrap(), vec![kindred_ref]);
    assert!(select_battlefield(&state, &catalog, &kindred_equipment, ctx).unwrap().is_empty());

    // Leveler bands advance Layer 7b stats and Layer 6 keywords, stacking beneath +1/+1 counters.
    assert_eq!(effective_creature(&state, &catalog, leveler_ref).unwrap().unwrap().power, 1);
    state.add_counters(leveler_ref, "level", 2).unwrap();
    assert_eq!(effective_creature(&state, &catalog, leveler_ref).unwrap().unwrap().power, 3);
    state.add_counters(leveler_ref, "level", 2).unwrap();
    state.add_counters(leveler_ref, "+1/+1", 1).unwrap();
    let leveled = effective_creature(&state, &catalog, leveler_ref).unwrap().unwrap();
    assert_eq!((leveled.power, leveled.toughness), (7, 7));
    assert!(leveled.has_keyword(Keyword::Flying));
    assert!(leveled.has_keyword(Keyword::Vigilance));

    // AttachedFormChange via form_changes adds Blue in Layer 5 and removes Flying in Layer 6.
    state.attach_to_object(form_ref, leveler_ref).unwrap();
    let attached_leveler = current_characteristics(&state, &catalog, leveler_ref)
        .unwrap()
        .unwrap();
    assert!(attached_leveler.colors.contains(&ManaColor::White));
    assert!(attached_leveler.colors.contains(&ManaColor::Blue));
    assert!(!attached_leveler.has_keyword(Keyword::Flying));
    assert!(attached_leveler.has_keyword(Keyword::Vigilance));

    // HexproofQuality and GrantedAbility survive on ResultValues.
    let early = np_rules_layers::forms::early_facts(&super::runtime_host::RuntimeLayerHost, &state, &catalog, state.object(devoid_ref).unwrap()).unwrap();
    let sources = np_rules_layers::modifiers::StaticSources::collect(&super::runtime_host::RuntimeLayerHost, &state, &catalog).unwrap();
    let raw = np_rules_layers::modifiers::current_values(&super::runtime_host::RuntimeLayerHost, &state, state.object(devoid_ref).unwrap(), &early, &sources).unwrap();
    assert_eq!(
        raw.hexproof_from_qualities,
        vec![
            HexproofQuality::Color {
                color: ManaColor::Black,
            },
            HexproofQuality::Colorless,
        ]
    );
    assert_eq!(
        raw.granted_abilities,
        vec![
            GrantedAbility::Flash,
            GrantedAbility::WardGeneric { mana_cost: 2 },
        ]
    );
}
