#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::{
    Card, CommanderDesignationId, FixtureCard, GameConfig, ObjectKind, SeatId, State, StateError,
    Zone, archive::LegacyCheckpointArchive,
};

pub(super) fn match_state(seed: u64, seats: usize) -> State {
    State::empty(
        "native-state-test".into(),
        seed,
        SeatId(0),
        GameConfig::default(),
        (0..seats).map(|seat| (format!("player-{seat}"), 40)),
    )
    .unwrap()
}

fn capture_state_observations(filename: &str, observations: serde_json::Value) {
    if let Some(directory) = std::env::var_os("NP_NATIVE_FIELD_EVIDENCE_DIR") {
        std::fs::write(
            std::path::PathBuf::from(directory).join(filename),
            serde_json::to_vec_pretty(&observations).unwrap(),
        )
        .unwrap();
    }
}

fn add(
    state: &mut State,
    owner: SeatId,
    controller: SeatId,
    zone: Zone,
    commander: bool,
) -> super::ObjectRef {
    state
        .insert_card(
            FixtureCard {
                definition: "fixture-definition".into(),
                owner,
                controller,
                zone,
                tapped: false,
                commander,
            },
            ObjectKind::Card,
        )
        .unwrap()
}

#[test]
fn commander_choices_are_incarnation_local_and_control_is_not_a_zone_change() {
    let mut state = match_state(17, 2);
    let a = SeatId(0);
    let b = SeatId(1);
    let original = add(&mut state, a, a, Zone::Command, true);
    let designation = state.object(original).unwrap().commander.unwrap();
    let original_public_ref = state.object(original).unwrap().public_ref.clone();
    let stack = state.move_object(original, Zone::Stack, Some(a)).unwrap();
    let permanent = state
        .move_object(stack, Zone::Battlefield, Some(a))
        .unwrap();
    assert_ne!(
        original_public_ref,
        state.object(permanent).unwrap().public_ref
    );
    assert_eq!(
        state.object(original),
        Err(StateError::StaleObject(original))
    );

    state.add_counters(permanent, "+1/+1", 2).unwrap();
    state.mark_damage(permanent, 2, true).unwrap();
    state.set_tapped(permanent, true).unwrap();
    state.change_control(permanent, b).unwrap();
    let stolen = state.object(permanent).unwrap();
    assert_eq!((stolen.owner, stolen.controller), (a, b));
    assert_eq!(stolen.commander, Some(designation));
    assert_eq!(state.objects_in(b, Zone::Battlefield), &[permanent.id]);
    assert!(state.objects_in(a, Zone::Battlefield).is_empty());

    let grave = state.move_object(permanent, Zone::Graveyard, None).unwrap();
    let card = state.object(grave).unwrap();
    assert_eq!(card.controller, a);
    assert_eq!(card.commander, Some(designation));
    assert!(card.commander_zone_pending);
    assert_eq!(card.commander_zone_choice_occurrence(), None);
    assert!(!card.tapped);
    assert!(!card.deathtouch_damage);
    assert!(card.counters.is_empty());
    state.clear_commander_zone_pending(grave).unwrap();
    assert!(!state.object(grave).unwrap().commander_zone_pending);
    assert_eq!(
        state
            .object(grave)
            .unwrap()
            .commander_zone_choice_occurrence(),
        Some(grave)
    );
    assert!(state.clear_commander_zone_pending(grave).is_err());

    let exile = state.move_object(grave, Zone::Exile, None).unwrap();
    assert_eq!(state.object(exile).unwrap().commander, Some(designation));
    assert!(state.object(exile).unwrap().commander_zone_pending);
    assert_eq!(
        state
            .object(exile)
            .unwrap()
            .commander_zone_choice_occurrence(),
        None
    );
    let command = state.move_object(exile, Zone::Command, None).unwrap();
    assert!(!state.object(command).unwrap().commander_zone_pending);
    state.record_commander_cast(a, designation).unwrap();
    state.commander_damage(b, designation, 8).unwrap();
    assert_eq!(state.player(a).unwrap().commander_casts[&designation], 1);
    assert_eq!(
        state.player(b).unwrap().commander_damage[&CommanderDesignationId(designation.0)],
        8
    );
}

#[test]
fn named_streams_and_order_resume_exactly_after_snapshot_roundtrip() {
    let mut state = match_state(42, 2);
    let a = SeatId(0);
    let b = SeatId(1);
    for owner in [a, b] {
        for _ in 0..10 {
            add(&mut state, owner, owner, Zone::Library, false);
        }
        state.shuffle_opening(owner).unwrap();
    }
    let saved = serde_json::to_string(&state.snapshot("test-catalog")).unwrap();
    let snapshot: super::Snapshot = serde_json::from_str(&saved).unwrap();
    let mut restored = snapshot.state().clone();
    assert!(restored.rng_position(Some("opening-library:0")) >= 9);

    let b_order = state.objects_in(b, Zone::Library).to_vec();
    state.shuffle_library(a).unwrap();
    restored.shuffle_library(a).unwrap();
    assert_eq!(
        state.objects_in(a, Zone::Library),
        restored.objects_in(a, Zone::Library)
    );
    assert_eq!(state.objects_in(b, Zone::Library), b_order);
    assert!(state.rng_position(Some("library-shuffles:0")) >= 9);
    assert_eq!(state.rng_position(Some("library-shuffles:1")), 0);

    let top = state.top_of_library(a).unwrap();
    let drawn = state.draw(a, 3).unwrap();
    assert_eq!(top.id, drawn[0].id);
    assert!(matches!(state.object(top), Err(StateError::StaleObject(_))));
    assert_eq!(
        state
            .object(drawn[0])
            .unwrap()
            .known_to
            .iter()
            .copied()
            .collect::<Vec<_>>(),
        vec![a]
    );
    assert!(state.object(drawn[0]).unwrap().revealed_to.is_empty());
    state.bottom_hand(a, &[drawn[1], drawn[0]]).unwrap();
    assert_eq!(
        state.objects_in(a, Zone::Library)[..2],
        [drawn[1].id, drawn[0].id]
    );
    assert_eq!(state.draw(a, 100).unwrap().len(), 9);
    assert!(state.player(a).unwrap().attempted_empty_draw);
}

#[test]
fn failed_move_and_simultaneous_elimination_leave_exact_liveness_and_custody() {
    let mut state = match_state(5, 4);
    let a = SeatId(0);
    let b = SeatId(1);
    let c = SeatId(2);
    let permanent = add(&mut state, a, b, Zone::Battlefield, false);
    let departed_pair_custody = add(&mut state, c, b, Zone::Battlefield, false);
    let before = serde_json::to_string(&state).unwrap();
    assert!(
        state
            .move_object(permanent, Zone::Graveyard, Some(b))
            .is_err()
    );
    assert!(state.eliminate_many(&[b, b]).is_err());
    assert_eq!(serde_json::to_string(&state).unwrap(), before);

    state.eliminate_many(&[b, c]).unwrap();
    assert_eq!(state.live_seats().collect::<Vec<_>>(), vec![a, SeatId(3)]);
    assert_eq!(state.object(permanent).unwrap().controller, a);
    assert_eq!(state.objects_in(a, Zone::Battlefield), &[permanent.id]);
    assert!(state.object(departed_pair_custody).is_err());
    assert_eq!(
        state
            .card(departed_pair_custody.id)
            .map(|card: &Card| card.zone),
        Some(Zone::Outside)
    );
    assert!(state.objects_in(c, Zone::Battlefield).is_empty());
}

#[test]
fn native_concession_freezes_departed_life_and_restores_the_exact_total() {
    use std::sync::Arc;

    use crate::game::{
        Game, Viewer,
        wire::{Action, ChoiceInput, ChoiceValue, Command, Selection},
    };

    let (catalog, _) = admission_catalogs();
    let catalog = Arc::new(catalog);
    let a = SeatId(0);
    let b = SeatId(1);
    let fixture = super::Fixture {
        game_id: "departed-life-concession".into(),
        seed: 734,
        first_player: a,
        config: GameConfig::default(),
        players: [("A", 31), ("B", 19)]
            .into_iter()
            .map(|(label, life)| super::FixturePlayer {
                label: label.into(),
                life,
            })
            .collect(),
        cards: Vec::new(),
    };
    let mut game = Game::from_checked_fixture(catalog.clone(), fixture).unwrap();
    let before = game.trusted_state().departed_life(b);
    assert_eq!(before, None);

    let issue = |game: &Game, seat: SeatId, action: Action, selection: Selection| {
        let decision = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| offer.action == action)
            .unwrap();
        Command {
            pilot: seat,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection,
        }
    };
    let pass = issue(&game, a, Action::Pass, Selection::default());
    game.submit(&pass).unwrap();
    let concede = issue(
        &game,
        b,
        Action::Concede,
        Selection {
            choices: vec![ChoiceInput {
                slot: "concede".into(),
                values: vec![ChoiceValue::Option {
                    id: "confirm".into(),
                }],
            }],
        },
    );
    game.submit(&concede).unwrap();
    let current = game.trusted_state().departed_life(b);
    assert_eq!(current, Some(19));
    assert_eq!(game.trusted_state().departed_life(a), None);
    let public = game.observe(Viewer::Spectator).unwrap();
    let projected = public
        .players
        .iter()
        .find(|player| player.seat == b)
        .unwrap();
    assert!(projected.eliminated);
    assert_eq!(projected.life, 19);

    let saved = serde_json::to_vec(&game.snapshot()).unwrap();
    let duplicate = game.submit(&concede).unwrap_err();
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), saved);
    let restored = Game::restore(catalog, serde_json::from_slice(&saved).unwrap()).unwrap();
    assert_eq!(restored.trusted_state().departed_life(b), Some(19));
    assert_eq!(serde_json::to_vec(&restored.snapshot()).unwrap(), saved);
    let mut staged = restored.trusted_state().clone();
    assert!(staged.add_life(b, 4).is_err());
    assert_eq!(&staged, restored.trusted_state());

    capture_state_observations(
        "state-departed-life.json",
        serde_json::json!({
            "before": {"departed_life": before},
            "after": {"departed_life": current, "public_life": projected.life},
            "outside_scope": {"departed_life": restored.trusted_state().departed_life(a)},
            "restored": {"departed_life": restored.trusted_state().departed_life(b)},
            "refused": {"departed_life": staged.departed_life(b), "error": duplicate.code},
        }),
    );
}

#[test]
fn control_history_uses_the_acquiring_players_turns_and_retires_on_movement() {
    use super::{AcquiredControlTurnCount, Fixture, FixturePlayer, Snapshot};
    use crate::game::events::{self, EventKind};

    let (catalog, _) = admission_catalogs();
    let a = SeatId(0);
    let b = SeatId(1);
    let mut state = State::from_fixture(
        &catalog,
        Fixture {
            game_id: "control-acquisition-own-turn".into(),
            seed: 506,
            first_player: a,
            config: GameConfig::default(),
            players: ["A", "B"]
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .to_vec(),
            cards: vec![FixtureCard {
                definition: COMMANDER.into(),
                owner: b,
                controller: b,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            }],
        },
    )
    .unwrap();
    let permanent = state.cards().next().unwrap().reference();
    state.begin_player_turn(a).unwrap();
    state.begin_player_turn(b).unwrap();
    state.begin_player_turn(a).unwrap();
    state.scheduler.turn.number = 3;
    let before = state.object(permanent).unwrap();
    let original_count = before.acquired_control_turn_count();
    assert_eq!(
        before.acquired_control_turn_count(),
        Some(AcquiredControlTurnCount::Count(0))
    );
    assert!(state.controlled_since_own_turn_start(before).unwrap());

    let control = events::change_permanent_control(&mut state, permanent, a)
        .unwrap()
        .unwrap();
    assert!(
        matches!(events::event_at(&state, control).map(|event| &event.kind),
        Some(EventKind::ControlChanged { permanent: changed, previous, controller, .. })
            if (*changed, *previous, *controller) == (permanent, b, a))
    );
    let controlled = state.object(permanent).unwrap();
    let acquired_count = controlled.acquired_control_turn_count();
    let control_sequence = controlled.control_since;
    let recently_acquired = !state.controlled_since_own_turn_start(controlled).unwrap();
    assert_eq!(
        controlled.acquired_control_turn_count(),
        Some(AcquiredControlTurnCount::Count(2))
    );
    assert!(!state.controlled_since_own_turn_start(controlled).unwrap());

    let bytes = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
    let decoded: Snapshot = serde_json::from_slice(&bytes).unwrap();
    let mut restored = decoded.restore(&catalog).unwrap();
    assert_eq!(restored, state);
    let restored_count = restored
        .object(permanent)
        .unwrap()
        .acquired_control_turn_count();
    restored.begin_player_turn(b).unwrap();
    assert!(
        !restored
            .controlled_since_own_turn_start(restored.object(permanent).unwrap())
            .unwrap()
    );
    restored.begin_player_turn(a).unwrap();
    assert!(
        restored
            .controlled_since_own_turn_start(restored.object(permanent).unwrap())
            .unwrap()
    );

    let gone = restored.move_object(permanent, Zone::Exile, None).unwrap();
    assert_eq!(
        restored.object(gone).unwrap().acquired_control_turn_count(),
        None
    );
    let rejected = restored.clone();
    let error = events::change_permanent_control(&mut restored, permanent, b).unwrap_err();
    assert_eq!(restored, rejected);
    capture_state_observations(
        "state-controller-own-turn.json",
        serde_json::json!({
            "before": {"acquired_control_turn_count": original_count},
            "after": {
                "acquired_control_turn_count": acquired_count,
                "global_turn_sequence": control_sequence,
                "recently_acquired": recently_acquired,
                "event": control,
            },
            "restored": {"acquired_control_turn_count": restored_count},
            "refused": {
                "acquired_control_turn_count": restored.object(gone).unwrap().acquired_control_turn_count(),
                "error": error.to_string(),
            },
        }),
    );
}

#[test]
fn archival_unknown_fields_roundtrip_losslessly_and_cannot_execute() {
    let source = r#"  { "schema_version": 3, "kind": "authoritative-checkpoint", "state":
        { "game_id": "historical", "cards": {}, "players": {},
          "unrecognized_future_field": {"counter": 90071992547409932452} } }  "#;
    let supplemental = std::collections::BTreeMap::from([
        ("events.jsonl".to_owned(), br#"{"id":1}"#.to_vec()),
        ("initial-checkpoint.json.gz".to_owned(), vec![31, 139, 8, 0]),
        ("private-variant-checkpoint".to_owned(), vec![0, 255, 1]),
    ]);
    let archive = LegacyCheckpointArchive::parse(source.into())
        .unwrap()
        .with_members(supplemental.clone())
        .unwrap();
    assert_eq!(archive.game_id(), "historical");
    assert_eq!(archive.original().as_bytes(), source.as_bytes());
    assert_eq!(archive.members(), &supplemental);
    assert!(matches!(
        archive.into_native(),
        Err(StateError::Unsupported(_))
    ));
}

const COMMANDER: &str = "cfb756dd-6fe1-430a-8f04-8b10cac62a86";
const PLAINS: &str = "bc71ebf6-2056-41f7-be35-b2e5c34afa99";
const INELIGIBLE: &str = "a3fb7228-e76b-4e96-a40e-20b5fed75685";

fn admission_catalogs() -> (crate::game::Catalog, crate::game::Catalog) {
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationSpec, CardDefinition, CardProvenance, CardType,
        ManaColor, ManaCost, fixture_catalog,
    };

    let pin = "0".repeat(64);
    let source = CardProvenance {
        oracle_source_hash: pin.clone(),
        rulings_source_hash: pin.clone(),
        card_program_fingerprint: pin,
        commander_legal: true,
    };
    let commander = CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: COMMANDER.into(),
        name: "Isamaru, Hound of Konda".into(),
        card_types: vec![CardType::Creature],
        legendary: true,
        world: false,
        basic: false,
        token: false,
        subtypes: vec!["Dog".into()],
        power: Some(2),
        toughness: Some(2),
        keywords: Vec::new(),
        snow: false,
        color_identity: vec![ManaColor::White],
        colors: vec![ManaColor::White],
        aura_enchant: None,
        mana_cost: Some(ManaCost {
            generic: 0,
            colored: [1, 0, 0, 0, 0, 0],
        }),
        abilities: vec![AbilityDefinition {
            id: format!("{COMMANDER}:spell"),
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
        source: source.clone(),
        saga_final_chapter: None,
    };
    let plains = CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: PLAINS.into(),
        name: "Plains".into(),
        card_types: vec![CardType::Land],
        legendary: false,
        world: false,
        basic: true,
        token: false,
        subtypes: vec!["Plains".into()],
        power: None,
        toughness: None,
        keywords: Vec::new(),
        snow: false,
        color_identity: vec![ManaColor::White],
        colors: Vec::new(),
        aura_enchant: None,
        mana_cost: None,
        abilities: vec![AbilityDefinition {
            id: format!("{PLAINS}:mana"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::White),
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
        }],
        source,
            saga_final_chapter: None,
    };
    let mut ineligible = plains.clone();
    ineligible.id = INELIGIBLE.into();
    ineligible.name = "Ineligible test land".into();
    ineligible.abilities[0].id = format!("{INELIGIBLE}:mana");
    ineligible.source.commander_legal = false;
    let other_catalog = fixture_catalog(vec![commander.clone(), plains.clone()]).unwrap();
    let catalog = fixture_catalog(vec![commander, plains, ineligible]).unwrap();
    (catalog, other_catalog)
}

#[test]
fn setup_delegates_deck_admission_and_restore_requires_the_same_catalog() {
    use crate::game::{
        artifacts::ManaColor,
        state::{DeckSetup, PlayerSetup},
    };

    let (catalog, other_catalog) = admission_catalogs();
    let setup = DeckSetup {
        game_id: "configured-native-setup".into(),
        players: ["a", "b"]
            .map(|label| PlayerSetup {
                label: label.into(),
                library: vec![PLAINS.into(); 99],
                commanders: vec![COMMANDER.into()],
            })
            .to_vec(),
        seed: 543,
        first_player: SeatId(1),
        config: GameConfig {
            starting_life: 30,
            ..GameConfig::default()
        },
    };
    let mut invalid = setup.clone();
    invalid.players[0].library[40] = INELIGIBLE.into();
    assert!(matches!(
        State::new(&catalog, invalid),
        Err(StateError::Deck(_))
    ));
    let mut invalid = setup.clone();
    invalid.players[0].library.pop();
    assert!(matches!(
        State::new(&catalog, invalid),
        Err(StateError::Deck(_))
    ));

    let state = State::new(&catalog, setup).unwrap();
    assert_eq!(state.starting_player(), SeatId(1));
    assert_eq!(state.objects_in(SeatId(1), Zone::Library).len(), 99);
    assert_eq!(state.player(SeatId(0)).unwrap().life, 30);
    assert_eq!(
        state.commander_colors(&catalog, SeatId(0)).unwrap(),
        vec![ManaColor::White]
    );
    let stolen = State::from_fixture(
        &catalog,
        super::Fixture {
            game_id: "registered-colors".into(),
            seed: 543,
            first_player: SeatId(0),
            config: GameConfig::default(),
            players: ["owner", "controller"]
                .map(|label| super::FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .to_vec(),
            cards: vec![FixtureCard {
                definition: COMMANDER.into(),
                owner: SeatId(0),
                controller: SeatId(1),
                zone: Zone::Battlefield,
                tapped: false,
                commander: true,
            }],
        },
    )
    .unwrap();
    assert_eq!(
        stolen.commander_colors(&catalog, SeatId(0)).unwrap(),
        vec![ManaColor::White]
    );
    assert!(
        stolen
            .commander_colors(&catalog, SeatId(1))
            .unwrap()
            .is_empty()
    );

    let snapshot = state.snapshot(catalog.fingerprint());
    assert!(matches!(
        snapshot.clone().restore(&other_catalog),
        Err(StateError::InvalidSnapshot(_))
    ));
    let mut forged_state = snapshot.state().clone();
    forged_state
        .cards
        .get_mut(&super::ObjectId(1))
        .unwrap()
        .face_down = true;
    let mut forged_json = serde_json::to_value(&snapshot).unwrap();
    forged_json["state"] = serde_json::to_value(&forged_state).unwrap();
    let forged: super::Snapshot = serde_json::from_value(forged_json).unwrap();
    assert!(matches!(
        forged.restore(&catalog),
        Err(StateError::Unsupported(_))
    ));
    let mut forged_state = snapshot.state().clone();
    let stolen = forged_state.cards.get_mut(&super::ObjectId(1)).unwrap();
    stolen.controller = SeatId(1);
    let mut forged_json = serde_json::to_value(&snapshot).unwrap();
    forged_json["state"] = serde_json::to_value(&forged_state).unwrap();
    let forged: super::Snapshot = serde_json::from_value(forged_json).unwrap();
    assert!(matches!(
        forged.restore(&catalog),
        Err(StateError::InvalidSnapshot(_))
    ));
    let good = snapshot.restore(&catalog).unwrap();
    assert_eq!(
        serde_json::to_string(&state).unwrap(),
        serde_json::to_string(&good).unwrap()
    );
}

#[test]
fn direct_hand_library_movement_cannot_reuse_a_declined_commander_choice() {
    let mut state = match_state(31, 2);
    let a = SeatId(0);
    let original = add(&mut state, a, a, Zone::Battlefield, true);
    let grave = state.move_object(original, Zone::Graveyard, None).unwrap();
    state.clear_commander_zone_pending(grave).unwrap();
    let before = state.clone();
    for destination in [Zone::Hand, Zone::Library] {
        assert!(matches!(
            state.move_object(grave, destination, None),
            Err(StateError::Unsupported(_))
        ));
    }
    assert_eq!(state, before);
    let exile = state.move_object(grave, Zone::Exile, None).unwrap();
    let command = state.move_object(exile, Zone::Command, None).unwrap();
    assert_eq!(state.object(command).unwrap().zone, Zone::Command);
}

#[test]
fn unsupported_commander_draw_or_hand_return_preflights_the_whole_operation() {
    let a = SeatId(0);
    let mut state = match_state(32, 2);
    // Trusted fixture represents a commander already allowed into the library.
    let commander = add(&mut state, a, a, Zone::Library, true);
    let ordinary = add(&mut state, a, a, Zone::Library, false);
    let before = state.clone();
    assert!(matches!(state.draw(a, 3), Err(StateError::Unsupported(_))));
    assert_eq!(state, before);
    assert!(!state.player(a).unwrap().attempted_empty_draw);
    assert_eq!(state.top_of_library(a), Some(ordinary));
    assert_eq!(state.draw(a, 1).unwrap()[0].id, ordinary.id);
    assert_eq!(state.top_of_library(a), Some(commander));

    let mut state = match_state(33, 2);
    let ordinary = add(&mut state, a, a, Zone::Hand, false);
    let commander = add(&mut state, a, a, Zone::Hand, true);
    let before = state.clone();
    assert!(matches!(
        state.bottom_hand(a, &[ordinary, commander]),
        Err(StateError::Unsupported(_))
    ));
    assert!(matches!(
        state.return_hand_to_library(a),
        Err(StateError::Unsupported(_))
    ));
    assert_eq!(state, before);
    let named = state.object(commander).unwrap().commander;
    let spell = state.move_object(commander, Zone::Stack, Some(a)).unwrap();
    assert_eq!(state.object(spell).unwrap().commander, named);
}

#[test]
fn a_library_shuffle_ends_positional_knowledge_even_if_the_singleton_stays_on_top() {
    let mut state = match_state(34, 2);
    let a = SeatId(0);
    let b = SeatId(1);
    let revealed = add(&mut state, a, a, Zone::Library, false);
    let remembered = add(&mut state, b, b, Zone::Library, false);
    {
        let card = state.object_mut(revealed).unwrap();
        card.known_to.insert(b);
        card.revealed_to.insert(b);
    }
    state.object_mut(remembered).unwrap().known_to.insert(a);
    let public_ref = state.object(revealed).unwrap().public_ref.clone();
    state.shuffle_library(a).unwrap();
    let current = state.top_of_library(a).unwrap();
    assert_eq!(current.id, revealed.id);
    assert!(matches!(
        state.object(revealed),
        Err(StateError::StaleObject(_))
    ));
    let card = state.object(current).unwrap();
    assert!(card.known_to.is_empty() && card.revealed_to.is_empty());
    assert_ne!(card.public_ref, public_ref);
    assert!(state.object(remembered).unwrap().known_to.contains(&a));
    state.shuffle_library(b).unwrap();
    assert_eq!(state.top_of_library(b), Some(remembered));
    assert!(state.object(remembered).unwrap().known_to.is_empty());
}

#[test]
fn reattachment_and_departure_keep_exact_reciprocal_edges() {
    let mut state = match_state(46, 2);
    let a = SeatId(0);
    let b = SeatId(1);
    let gear = add(&mut state, a, a, Zone::Battlefield, false);
    let first = add(&mut state, a, a, Zone::Battlefield, false);
    let next = add(&mut state, a, a, Zone::Battlefield, false);
    state.attach_to_object(gear, first).unwrap();
    assert!(state.object(first).unwrap().attachments.contains(&gear));
    assert_eq!(
        state.object(gear).unwrap().attached_to,
        Some(super::AttachmentTarget::Object(first))
    );
    let before = state.clone();
    assert!(state.attach_to_object(first, gear).is_err());
    assert_eq!(state, before);

    state.change_control(first, b).unwrap();
    assert_eq!(
        state.object(gear).unwrap().attached_to,
        Some(super::AttachmentTarget::Object(first))
    );
    state.attach_to_object(gear, next).unwrap();
    assert!(state.object(first).unwrap().attachments.is_empty());
    assert!(state.object(next).unwrap().attachments.contains(&gear));
    let moved = state.move_object(next, Zone::Graveyard, None).unwrap();
    assert!(state.object(moved).unwrap().attachments.is_empty());
    assert!(state.object(gear).unwrap().attached_to.is_none());
    assert!(matches!(
        state.attach_to_object(gear, next),
        Err(StateError::StaleObject(_))
    ));
}

#[test]
fn cessation_removes_token_membership_without_movement_or_rng() {
    let mut state = match_state(47, 2);
    let a = SeatId(0);
    let token = state.create_token("test-token".into(), a).unwrap();
    assert!(state.cease_object(token).is_err());
    let departure = state.move_object(token, Zone::Graveyard, None).unwrap();
    let before_timestamp = state.timestamp();
    let before_rng = state.rng_position(None);
    let lki = state.cease_object(departure).unwrap();
    assert!(state.objects_in(a, Zone::Graveyard).is_empty());
    assert!(state.card(departure.id).is_none());
    assert_eq!(lki.reference, departure);
    assert_eq!(lki.zone, Zone::Graveyard);
    assert!(state.recognized_incarnation(token) && state.recognized_incarnation(departure));
    assert_eq!(state.object_lki(departure).unwrap(), lki);
    assert!(state.object_lki(token).is_err());
    assert_eq!(state.timestamp(), before_timestamp);
    assert_eq!(state.rng_position(None), before_rng);
}

#[test]
fn paired_counters_and_mana_overflow_commit_atomically() {
    let mut state = match_state(48, 2);
    let a = SeatId(0);
    let creature = add(&mut state, a, a, Zone::Battlefield, false);
    state.add_counters(creature, "+1/+1", 3).unwrap();
    state.add_counters(creature, "-1/-1", 2).unwrap();
    assert_eq!(state.cancel_opposed_counters(creature).unwrap(), 2);
    assert_eq!(
        state.object(creature).unwrap().counters,
        std::collections::BTreeMap::from([("+1/+1".into(), 1)])
    );
    state.set_mana(a, [0, 0, 0, u32::MAX, 0, 0]).unwrap();
    assert!(state.add_mana(a, [1, 0, 0, 1, 0, 0]).is_err());
    assert_eq!(state.player(a).unwrap().mana, [0, 0, 0, u32::MAX, 0, 0]);
}

#[test]
fn late_transaction_error_restores_prefix_state_and_same_command() {
    use std::sync::Arc;

    use crate::game::{
        Game,
        events::{self, EventKind},
        scheduler::{self, Step},
        state::{DeckSetup, PlayerSetup},
        wire::{Action, Command, Selection, Viewer},
    };

    fn chosen(game: &Game, wanted: impl Fn(&Action) -> bool) -> Command {
        let pilot = game.decision_owner().expect("ordinary decision");
        let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| wanted(&offer.action))
            .unwrap();
        Command {
            pilot,
            decision_id: decision.id,
            offer_id: offer.id,
            expected_revision: decision.revision,
            selection: Selection::default(),
        }
    }

    let a = SeatId(0);
    let b = SeatId(1);
    let catalog = Arc::new(admission_catalogs().0);
    let mut game = Game::create(
        Arc::clone(&catalog),
        DeckSetup {
            game_id: "transaction-rollback".into(),
            players: ["A", "B"]
                .map(|label| PlayerSetup {
                    label: label.into(),
                    library: vec![PLAINS.into(); 99],
                    commanders: vec![COMMANDER.into()],
                })
                .to_vec(),
            seed: 547,
            first_player: a,
            config: GameConfig::default(),
        },
    )
    .unwrap();
    for expected in [Action::Keep, Action::Keep, Action::Pass, Action::Pass] {
        let command = chosen(&game, |action| action == &expected);
        game.submit(&command).unwrap();
    }
    let saved = game.snapshot();
    assert_eq!(scheduler::turn(saved.state()).step, Step::PrecombatMain);
    let command = chosen(&game, |action| matches!(action, Action::PlayLand { .. }));
    let before = serde_json::to_vec(&saved).unwrap();
    let mut working = saved.state().clone();
    let sibling = working.clone();
    assert!(working.cards.shares_index(&sibling.cards));
    let prefix = events::journal(saved.state());
    let last = events::tail(saved.state());
    let allocation = events::journal(&working).as_ptr();
    assert!(!std::ptr::eq(
        allocation,
        events::journal(&sibling).as_ptr()
    ));

    let failed = (|| -> Result<(), &'static str> {
        let mut stage = working.stage_transaction();
        let staged = stage.state_mut();
        assert!(std::ptr::eq(allocation, events::journal(staged).as_ptr()));
        assert_eq!(events::journal(staged), prefix);
        let transition = scheduler::submit(&catalog, staged, &command).unwrap();
        assert_eq!(transition.revision, saved.state().revision() + 1);
        assert_eq!(staged.objects_in(a, Zone::Battlefield).len(), 1);
        assert!(!staged.cards.shares_index(&sibling.cards));
        assert_eq!(&events::journal(staged)[..prefix.len()], prefix);
        assert!(events::tail(staged) > last);

        staged.random_below(Some("rollback-witness"), 37).unwrap();
        staged.scheduler.turn.number += 1;
        staged.scheduler.turn.active = b;
        staged.begin_player_turn(b).unwrap();
        assert_ne!(staged.rng_position(Some("rollback-witness")), 0);
        assert_eq!(staged.player(b).unwrap().turns_begun, 1);
        let added = events::emit_caused(
            staged,
            last,
            EventKind::CardDrawn {
                seat: b,
                facts: None,
            },
        )
        .unwrap();
        assert_eq!(
            Some(last),
            events::events_after(staged, last).last().unwrap().cause
        );
        assert_eq!(events::tail(staged), added);
        Err("late postcondition")
    })();
    assert_eq!(failed, Err("late postcondition"));
    assert_eq!(
        serde_json::to_vec(&working.snapshot(catalog.fingerprint())).unwrap(),
        before
    );
    assert_eq!(
        serde_json::to_vec(&sibling.snapshot(catalog.fingerprint())).unwrap(),
        before
    );
    assert!(working.cards.shares_index(&sibling.cards));
    assert_eq!(events::tail(&working), last);
    assert!(events::events_after(&working, last).is_empty());

    let mut restored = Game::restore(
        Arc::clone(&catalog),
        working.snapshot(catalog.fingerprint()),
    )
    .unwrap();
    let mut rewound = Game::restore(catalog, serde_json::from_slice(&before).unwrap()).unwrap();
    let expected = game.submit(&command).unwrap();
    for replay in [&mut restored, &mut rewound] {
        let accepted = replay.submit(&command).unwrap();
        assert_eq!(accepted.revision, expected.revision);
        assert_eq!(accepted.events, expected.events);
        assert_eq!(
            serde_json::to_vec(&replay.snapshot()).unwrap(),
            serde_json::to_vec(&game.snapshot()).unwrap()
        );
    }
    assert_eq!(expected.events.first().unwrap().id.0, last.0 + 1);
    assert_eq!(events::journal(&sibling), prefix);
}

#[test]
fn unwinding_transaction_restores_owned_and_causal_history() {
    use std::panic::{AssertUnwindSafe, catch_unwind};

    use crate::game::events::{self, EventKind};

    let a = SeatId(0);
    let b = SeatId(1);
    let mut state = match_state(59, 2);
    let card = add(&mut state, a, a, Zone::Hand, false);
    let initial = events::emit(
        &mut state,
        EventKind::CardDrawn {
            seat: a,
            facts: None,
        },
    )
    .unwrap();
    let last = events::emit_caused(
        &mut state,
        initial,
        EventKind::CardDrawn {
            seat: b,
            facts: None,
        },
    )
    .unwrap();
    let before = serde_json::to_vec(&state).unwrap();
    let sibling = state.clone();
    let raised = catch_unwind(AssertUnwindSafe(|| {
        let mut transaction = state.stage_transaction();
        let staged = transaction.state_mut();
        staged
            .move_object(card, Zone::Battlefield, Some(a))
            .unwrap();
        assert!(!staged.cards.shares_index(&sibling.cards));
        staged.random_below(Some("unwind"), 17).unwrap();
        staged.begin_player_turn(b).unwrap();
        let added = events::emit_caused(
            staged,
            last,
            EventKind::CardDrawn {
                seat: a,
                facts: None,
            },
        )
        .unwrap();
        assert_eq!(added.0, last.0 + 1);
        panic!("late unwind witness");
    }));
    assert_eq!(
        raised.unwrap_err().downcast_ref::<&str>(),
        Some(&"late unwind witness")
    );
    assert_eq!(serde_json::to_vec(&state).unwrap(), before);
    assert!(state.cards.shares_index(&sibling.cards));
    assert_eq!(events::tail(&state), last);
    let replacement = events::emit_caused(
        &mut state,
        last,
        EventKind::CardDrawn {
            seat: b,
            facts: None,
        },
    )
    .unwrap();
    assert_eq!(replacement.0, last.0 + 1);
    assert_eq!(events::events_after(&state, last)[0].cause, Some(last));
    state.events.validate().unwrap();
}

#[test]
fn exact_reversible_mana_undo_removes_only_the_last_bound_production() {
    let mut state = match_state(68, 2);
    let actor = SeatId(0);
    let source = add(&mut state, actor, actor, Zone::Battlefield, false);
    let predecessor = add(&mut state, actor, actor, Zone::Battlefield, false);
    let white = [1, 0, 0, 0, 0, 0];
    let red = [0, 0, 0, 1, 0, 0];
    state.add_mana(actor, white).unwrap();
    let old_lot = super::ManaSourceLot {
        source: predecessor,
        bundle: white,
        snow: false,
        production_event: None,
        restriction: None,
        retain_until: None,
        reversible: None,
    };
    state.record_mana_lot(actor, old_lot.clone()).unwrap();
    state.add_mana(actor, red).unwrap();
    state.set_tapped(source, true).unwrap();
    state.mark_permanent_activation(source).unwrap();
    let stamp = super::ReversibleManaStamp {
        ability: "test-mana".into(),
        turn_sequence: state.turn_sequence(),
        step: state.scheduler.turn.step,
        priority_epoch: state.scheduler.priority_epoch,
        before_pool: white,
        previous_activation_turn: None,
    };
    state
        .record_mana_lot(
            actor,
            super::ManaSourceLot {
                source,
                bundle: red,
                snow: false,
                production_event: None,
                restriction: None,
                retain_until: None,
                reversible: Some(stamp.clone()),
            },
        )
        .unwrap();

    let mut stale = stamp.clone();
    stale.before_pool = Default::default();
    let before = state.clone();
    assert!(state.undo_reversible_mana(actor, source, &stale).is_err());
    assert_eq!(state, before);
    assert_eq!(
        state.undo_reversible_mana(actor, source, &stamp).unwrap(),
        red
    );
    assert_eq!(state.player(actor).unwrap().mana, white);
    assert_eq!(state.mana_source_lots(actor).unwrap(), &[old_lot]);
    assert!(!state.object(source).unwrap().tapped);
    assert_eq!(state.object(source).unwrap().last_activation_turn, None);
}

#[test]
fn card_store_handoff_shares_rows_and_single_land_movement_forks_only_its_row() {
    use crate::game::{
        Game,
        wire::{Action, Command, Selection, Viewer},
    };
    use std::{collections::BTreeMap, sync::Arc};

    fn assert_send_sync<T: Send + Sync>() {}
    assert_send_sync::<State>();

    let catalog = Arc::new(admission_catalogs().0);
    let a = SeatId(0);
    let b = SeatId(1);
    let fixture = super::Fixture {
        game_id: "card-store-isolation".into(),
        seed: 389,
        first_player: a,
        config: GameConfig::default(),
        players: ["A", "B"]
            .map(|label| super::FixturePlayer {
                label: label.into(),
                life: 40,
            })
            .to_vec(),
        cards: [a, b]
            .map(|owner| FixtureCard {
                definition: PLAINS.into(),
                owner,
                controller: owner,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            })
            .to_vec(),
    };
    let mut passing = Game::from_checked_fixture(Arc::clone(&catalog), fixture).unwrap();
    let base = passing.snapshot();
    let base_state = base.state();
    let moved = base_state.objects_in(a, Zone::Hand)[0];
    let untouched = base_state.objects_in(b, Zone::Hand)[0];
    let exact = base_state.card(moved).unwrap().reference();
    let stale = super::ObjectRef {
        incarnation: exact.incarnation + 1,
        ..exact
    };
    let missing = super::ObjectRef {
        id: super::ObjectId(u64::MAX),
        ..exact
    };
    let mut rejected = base_state.clone();
    assert_eq!(
        rejected.object_mut(stale),
        Err(StateError::StaleObject(stale))
    );
    assert_eq!(
        rejected.object_mut(missing),
        Err(StateError::UnknownObject(missing.id))
    );
    assert!(rejected.cards.shares_index(&base_state.cards));
    let old_map = base_state.cards.iter().collect::<BTreeMap<_, _>>();
    assert_eq!(
        serde_json::to_vec(&base_state.cards).unwrap(),
        serde_json::to_vec(&old_map).unwrap()
    );
    let old_bytes = serde_json::to_vec(&base).unwrap();
    let decoded: super::Snapshot = serde_json::from_slice(&old_bytes).unwrap();
    assert_eq!(base, decoded);
    assert_eq!(serde_json::to_vec(&decoded).unwrap(), old_bytes);

    let decision = passing.observe(Viewer::Seat(a)).unwrap().decision.unwrap();
    let command = |wanted: fn(&Action) -> bool| {
        let offer = decision
            .offers
            .iter()
            .find(|offer| wanted(&offer.action))
            .unwrap();
        Command {
            pilot: a,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection::default(),
        }
    };
    passing
        .submit(&command(|action| *action == Action::Pass))
        .unwrap();
    assert_eq!(passing.decision_owner(), Some(b));
    assert!(
        passing
            .trusted_state()
            .cards
            .shares_index(&base_state.cards)
    );
    let pass_bytes = serde_json::to_vec(&passing.snapshot()).unwrap();

    let mut changed = Game::restore(Arc::clone(&catalog), base.clone()).unwrap();
    let mut restored = Game::restore(catalog, decoded).unwrap();
    let play = command(|action| matches!(action, Action::PlayLand { .. }));
    let receipt = changed.submit(&play).unwrap();
    assert_eq!(receipt.events, restored.submit(&play).unwrap().events);
    let cards = &changed.trusted_state().cards;
    assert!(!cards.shares_index(&base_state.cards));
    assert!(!cards.shares_card(&base_state.cards, moved));
    assert!(cards.shares_card(&base_state.cards, untouched));
    assert_eq!(base_state.card(moved).unwrap().zone, Zone::Hand);
    assert_eq!(
        changed.trusted_state().card(moved).unwrap().zone,
        Zone::Battlefield
    );
    assert_eq!(serde_json::to_vec(&passing.snapshot()).unwrap(), pass_bytes);
    assert_eq!(
        serde_json::to_vec(&restored.snapshot()).unwrap(),
        serde_json::to_vec(&changed.snapshot()).unwrap()
    );
    assert_eq!(serde_json::to_vec(&base).unwrap(), old_bytes);
}

#[test]
fn card_store_preserves_hidden_and_ceased_occurrences_in_sibling_states() {
    let owner = SeatId(0);
    let mut state = match_state(455, 2);
    let untouched = add(&mut state, owner, owner, Zone::Library, false);
    let exposed = add(&mut state, owner, owner, Zone::Library, false);
    let predecessor = state.clone();
    state.object_mut(exposed).unwrap().revealed_to.insert(owner);
    assert!(predecessor.object(exposed).unwrap().revealed_to.is_empty());
    state.shuffle_library(owner).unwrap();
    assert_eq!(state.object(exposed), Err(StateError::StaleObject(exposed)));
    assert!(predecessor.object(exposed).is_ok());
    assert!(state.cards.shares_card(&predecessor.cards, untouched.id));

    for _ in 0..3 {
        let token = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-token".into(),
                    owner,
                    controller: owner,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Token,
            )
            .unwrap();
        let departing = state.move_object(token, Zone::Graveyard, None).unwrap();
        let retained = state.clone();
        assert_eq!(state.retained_object_owner(token.id), Some(owner));
        let last = state.cease_object(departing).unwrap();
        assert_eq!(state.object_lki(departing).unwrap(), last);
        assert_eq!(state.retained_object_owner(token.id), Some(owner));
        assert_eq!(state.retained_object_owner(super::ObjectId(u64::MAX)), None);
        assert_eq!(
            state.object(departing),
            Err(StateError::UnknownObject(departing.id))
        );
        assert!(retained.object(departing).is_ok());
        assert!(state.cards.shares_card(&retained.cards, untouched.id));
    }
    assert!(predecessor.object(exposed).unwrap().revealed_to.is_empty());
}

#[test]
fn restricted_mana_pays_only_the_named_tier_and_failed_spends_leave_rows_unchanged() {
    use crate::game::artifacts::ManaSpendRestriction;

    let mut state = match_state(81, 2);
    let actor = SeatId(0);
    let source = add(&mut state, actor, actor, Zone::Battlefield, false);
    let red = [0, 0, 0, 1, 0, 0];
    let ordinary = [0, 0, 0, 2, 0, 0];
    let three = [0, 0, 0, 3, 0, 0];
    state.add_mana(actor, ordinary).unwrap();
    let lot = super::ManaSourceLot {
        source,
        bundle: red,
        snow: false,
        production_event: None,
        restriction: Some(ManaSpendRestriction::CreatureSpellOnly),
        retain_until: None,
        reversible: None,
    };
    state
        .commit_mana_production(actor, Some(source), std::slice::from_ref(&lot))
        .unwrap();
    assert!(state.object(source).unwrap().tapped);
    assert_eq!(state.player(actor).unwrap().mana, three);
    assert_eq!(state.restricted_mana_pool(actor).unwrap(), red);
    let before = state.clone();
    assert!(state.spend_mana(actor, three, [0; 6]).is_err());
    assert!(state.spend_mana(actor, red, ordinary).is_err());
    assert!(state.set_mana(actor, [0; 6]).is_err());
    assert_eq!(state, before);
    state.spend_mana(actor, ordinary, [0; 6]).unwrap();
    assert_eq!(state.player(actor).unwrap().mana, red);
    assert_eq!(state.mana_source_lots(actor).unwrap(), &[lot]);
    state.spend_mana(actor, red, red).unwrap();
    assert_eq!(state.player(actor).unwrap().mana, [0; 6]);
    assert!(state.mana_source_lots(actor).unwrap().is_empty());
}

#[test]
fn stale_counter_batch_keeps_the_original_amount_on_every_subject() {
    use crate::game::artifacts::CounterKind;
    use np_rules_state::host::CounterAmountUpdate;

    let actor = SeatId(0);
    let mut state = match_state(842, 2);
    let first = add(&mut state, actor, actor, Zone::Battlefield, false);
    let second = add(&mut state, actor, actor, Zone::Battlefield, false);
    state.add_counters(first, "+1/+1", 1).unwrap();
    let before = state.clone();
    let mut updates = [
        CounterAmountUpdate {
            object: first,
            counter: CounterKind::PlusOnePlusOne,
            before: 1,
            after: 0,
        },
        CounterAmountUpdate {
            object: second,
            counter: CounterKind::PlusOnePlusOne,
            before: 1,
            after: 2,
        },
    ];
    assert!(state.commit_counter_amounts(&updates).is_err());
    assert!(state.cards.shares_index(&before.cards));
    assert_eq!(state, before);
    updates[1].before = 0;
    state.commit_counter_amounts(&updates).unwrap();
    assert!(state.object(first).unwrap().counters.is_empty());
    assert_eq!(state.object(second).unwrap().counters["+1/+1"], 2);
}

#[test]
fn upkeep_accepts_a_later_occurrence_in_the_same_turn_and_restores_its_predecessor() {
    use crate::game::scheduler::Step;

    let (catalog, _) = admission_catalogs();
    let seat = SeatId(0);
    let mut state = match_state(805, 2);
    state.begin_player_turn(seat).unwrap();
    state.scheduler.turn.number = 1;
    state.scheduler.turn.step = Step::Upkeep;
    state.scheduler.step_occurrence = 2;
    let first = state.begin_player_upkeep(seat, 1, 2).unwrap();
    assert_eq!(first.previous, None);
    let before = state.clone();
    assert!(state.begin_player_upkeep(seat, 1, 2).is_err());
    assert_eq!(state, before);

    state.scheduler.step_occurrence = 4;
    let later = state.begin_player_upkeep(seat, 1, 4).unwrap();
    assert_eq!(later.previous, Some(first.current));
    assert_eq!(later.current.control_clock, first.current.control_clock);
    let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
    let restored: super::Snapshot = serde_json::from_slice(&saved).unwrap();
    let restored = restored.restore(&catalog).unwrap();
    assert_eq!(restored.previous_player_upkeep(seat), Some(first.current));
    assert_eq!(restored.player(seat).unwrap().upkeep_boundary, Some(later));
}

#[test]
fn permanent_counter_stamp_reflects_latest_placement_and_survives_partial_removal() {
    use crate::game::{
        artifacts::{CounterKind, instruction::CounterKeyword},
        events::{
            CounterDirection, ResolvedCounterLeg, commit_counters, prepare_resolved_counters,
        },
        rules_profile::RulesProfile,
    };

    let mut state = match_state(840, 2);
    state.config.rules_profile = RulesProfile::for_catalog_schema(6);
    let seat = SeatId(0);
    let permanent = add(&mut state, seat, seat, Zone::Battlefield, false);
    let flying = CounterKind::Keyword(CounterKeyword::Flying);
    let outcome = |state: &mut State, operands: &[(CounterDirection, u32)]| {
        let prepared = prepare_resolved_counters(
            state,
            operands
                .iter()
                .map(|&(direction, amount)| ResolvedCounterLeg {
                    object: permanent,
                    counter: flying,
                    direction,
                    amount,
                    cause: None,
                })
                .collect(),
        )
        .unwrap();
        commit_counters(state, prepared).unwrap()
    };
    assert_eq!(state.counter_timestamp(permanent, flying).unwrap(), None);
    outcome(&mut state, &[(CounterDirection::Place, 1)]);
    let first = state.counter_timestamp(permanent, flying).unwrap().unwrap();
    let repeated = outcome(
        &mut state,
        &[(CounterDirection::Place, 1), (CounterDirection::Remove, 1)],
    );
    assert_eq!(repeated.len(), 2);
    assert_eq!(state.object(permanent).unwrap().counters["flying"], 1);
    let latest = state.counter_timestamp(permanent, flying).unwrap().unwrap();
    assert!(latest > first);
    let before = state.clone();
    assert!(
        state
            .commit_ordered_counter_amounts(&[np_rules_state::host::CounterAmountUpdate {
                object: permanent,
                counter: flying,
                before: 0,
                after: 1,
            }])
            .is_err()
    );
    assert_eq!(state, before);

    let bytes = serde_json::to_vec(&state).unwrap();
    let mut restored: State = serde_json::from_slice(&bytes).unwrap();
    restored
        .validate_permanent_counter_timestamps(restored.object(permanent).unwrap())
        .unwrap();
    assert_eq!(
        restored.counter_timestamp(permanent, flying).unwrap(),
        Some(latest)
    );
    outcome(&mut restored, &[(CounterDirection::Remove, 1)]);
    assert_eq!(restored.counter_timestamp(permanent, flying).unwrap(), None);
    assert!(
        !restored
            .object(permanent)
            .unwrap()
            .counters
            .contains_key("flying")
    );
}

#[test]
fn snow_attribution_survives_a_mixed_ordinary_balance_until_its_exact_lot_is_spent() {
    let mut state = match_state(910, 2);
    let actor = SeatId(0);
    let ordinary = add(&mut state, actor, actor, Zone::Battlefield, false);
    let snow = add(&mut state, actor, actor, Zone::Battlefield, false);
    let red = [0, 0, 0, 1, 0, 0];
    let white = [1, 0, 0, 0, 0, 0];
    let from_snow = super::ManaSourceLot {
        source: snow,
        bundle: red,
        snow: true,
        production_event: None,
        restriction: None,
        retain_until: None,
        reversible: None,
    };
    state
        .commit_mana_production(actor, Some(snow), std::slice::from_ref(&from_snow))
        .unwrap();
    state
        .commit_mana_production(
            actor,
            Some(ordinary),
            &[super::ManaSourceLot {
                source: ordinary,
                bundle: white,
                snow: false,
                production_event: None,
                restriction: None,
                retain_until: None,
                reversible: None,
            }],
        )
        .unwrap();
    let before = state.clone();
    assert!(
        state
            .spend_mana_with_receipt(actor, [2, 0, 0, 0, 0, 0], [0; 6])
            .is_err()
    );
    assert_eq!(state, before);
    let ordinary_payment = state.spend_mana_with_receipt(actor, white, [0; 6]).unwrap();
    assert_eq!(
        ordinary_payment,
        [super::SpentManaPortion {
            source: ordinary,
            production_event: None,
            amounts: white,
        }]
    );
    assert_eq!(state.player(actor).unwrap().mana, red);
    assert_eq!(state.mana_source_lots(actor).unwrap(), &[from_snow]);
    let snow_colored_payment = state.spend_mana_with_receipt(actor, red, [0; 6]).unwrap();
    assert_eq!(
        snow_colored_payment,
        [super::SpentManaPortion {
            source: snow,
            production_event: None,
            amounts: red,
        }]
    );
    assert!(state.mana_source_lots(actor).unwrap().is_empty());
}

fn v6_test_catalog() -> crate::game::Catalog {
    use crate::game::artifacts::{
        AbilityKind, ActivationSpec, CardDefinition, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_card_provenance, fixture_catalog_v6,
    };

    const CREATURE_ID: &str = "20000000-0000-0000-0000-000000000001";
    const LAND_ID: &str = "20000000-0000-0000-0000-000000000002";
    const SPELL_ID: &str = "20000000-0000-0000-0000-000000000003";

    let source = fixture_card_provenance();
    let creature = CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: CREATURE_ID.into(),
        name: "State Test Creature".into(),
        card_types: vec![CardType::Creature],
        legendary: false,
        world: false,
        basic: false,
        token: false,
        snow: false,
        subtypes: vec!["bear".into()],
        power: Some(2),
        toughness: Some(2),
        keywords: Vec::new(),
        colors: vec![ManaColor::Green],
        color_identity: vec![ManaColor::Green],
        mana_cost: Some(ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 1, 0],
        }),
        aura_enchant: None,
        abilities: vec![fixture_ability(
            format!("{CREATURE_ID}:spell"),
            AbilityKind::Spell,
            Vec::new(),
            Vec::new(),
        )],
        source: source.clone(),
        saga_final_chapter: None,
    };
    let land = CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: LAND_ID.into(),
        name: "State Test Land".into(),
        card_types: vec![CardType::Land],
        legendary: false,
        world: false,
        basic: true,
        token: false,
        snow: false,
        subtypes: vec!["forest".into()],
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: vec![ManaColor::Green],
        mana_cost: None,
        aura_enchant: None,
        abilities: vec![fixture_ability(
            format!("{LAND_ID}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::Green),
            },
            Vec::new(),
            Vec::new(),
        )],
        source: source.clone(),
        saga_final_chapter: None,
    };
    let spell = CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: SPELL_ID.into(),
        name: "State Test Instant".into(),
        card_types: vec![CardType::Instant],
        legendary: false,
        world: false,
        basic: false,
        token: false,
        snow: false,
        subtypes: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: vec![ManaColor::Blue],
        color_identity: vec![ManaColor::Blue],
        mana_cost: Some(ManaCost {
            generic: 0,
            colored: [0, 1, 0, 0, 0, 0],
        }),
        aura_enchant: None,
        abilities: vec![fixture_ability(
            format!("{SPELL_ID}:spell"),
            AbilityKind::Spell,
            Vec::new(),
            vec![crate::game::artifacts::Operation::GainLife { amount: 1 }],
        )],
        source,
            saga_final_chapter: None,
    };
    fixture_catalog_v6(vec![creature, land, spell]).unwrap()
}

fn add_defined(
    state: &mut State,
    definition: &str,
    owner: SeatId,
    controller: SeatId,
    zone: Zone,
) -> super::ObjectRef {
    state
        .insert_card(
            FixtureCard {
                definition: definition.into(),
                owner,
                controller,
                zone,
                tapped: false,
                commander: false,
            },
            ObjectKind::Card,
        )
        .unwrap()
}

#[test]
fn all_five_face_down_forms_enforce_metadata_ward_costs_and_install_rules() {
    use super::FaceDownForm;
    use np_game_state::object_forms::FaceDownMetadata;
    use crate::game::artifacts::ManaCost;

    let catalog = v6_test_catalog();
    let creature_def = catalog.card("20000000-0000-0000-0000-000000000001").unwrap();
    let land_def = catalog.card("20000000-0000-0000-0000-000000000002").unwrap();
    let spell_def = catalog.card("20000000-0000-0000-0000-000000000003").unwrap();
    let morph_cost = ManaCost {
        generic: 2,
        colored: [0; 6],
    };

    for form in [
        FaceDownForm::Manifest,
        FaceDownForm::Morph,
        FaceDownForm::Disguise,
        FaceDownForm::Cloak,
        FaceDownForm::Megamorph,
    ] {
        assert_eq!(form.base_power_toughness(), (2, 2));
        assert!(form.is_colorless_nameless());
        assert!(form.is_turn_face_up_special_action());
        assert_eq!(
            form.grants_ward_two(),
            matches!(form, FaceDownForm::Disguise | FaceDownForm::Cloak)
        );
        assert_eq!(
            form.uses_printed_mana_cost(),
            matches!(form, FaceDownForm::Manifest | FaceDownForm::Cloak)
        );
        assert_eq!(
            form.uses_face_down_keyword_cost(),
            matches!(
                form,
                FaceDownForm::Morph | FaceDownForm::Disguise | FaceDownForm::Megamorph
            )
        );
        assert_eq!(
            form.grants_megamorph_counter(),
            form == FaceDownForm::Megamorph
        );
        let round: FaceDownForm =
            serde_json::from_str(&serde_json::to_string(&form).unwrap()).unwrap();
        assert_eq!(round, form);
    }

    assert!(FaceDownForm::Manifest.can_turn_face_up_with_mana_cost(creature_def));
    assert!(!FaceDownForm::Manifest.can_turn_face_up_with_mana_cost(land_def));
    assert!(!FaceDownForm::Cloak.can_turn_face_up_with_mana_cost(spell_def));
    assert!(!FaceDownForm::Morph.can_turn_face_up_with_mana_cost(creature_def));

    assert!(
        FaceDownMetadata::from_definition(FaceDownForm::Manifest, creature_def, Some(morph_cost))
            .is_err()
    );
    assert!(FaceDownMetadata::from_definition(FaceDownForm::Cloak, creature_def, Some(morph_cost))
        .is_err());
    assert!(
        FaceDownMetadata::from_definition(FaceDownForm::Morph, creature_def, None).is_err()
    );

    let mut state = match_state(920, 2);
    let actor = SeatId(0);
    let manifest_hand = add_defined(
        &mut state,
        "20000000-0000-0000-0000-000000000001",
        actor,
        actor,
        Zone::Hand,
    );
    let manifest_obj = state
        .move_object(manifest_hand, Zone::Battlefield, Some(actor))
        .unwrap();
    assert!(
        state
            .install_face_down_form(&catalog, manifest_obj, FaceDownForm::Manifest, None)
            .is_err()
    );

    for (form, cost) in [
        (FaceDownForm::Morph, Some(morph_cost)),
        (FaceDownForm::Disguise, Some(morph_cost)),
        (FaceDownForm::Cloak, None),
        (FaceDownForm::Megamorph, Some(morph_cost)),
    ] {
        let hand_obj = add_defined(
            &mut state,
            "20000000-0000-0000-0000-000000000001",
            actor,
            actor,
            Zone::Hand,
        );
        let obj = state
            .move_object(hand_obj, Zone::Battlefield, Some(actor))
            .unwrap();
        let meta = state
            .install_face_down_form(&catalog, obj, form, cost)
            .unwrap();
        assert!(meta.can_turn_face_up);
        assert_eq!(state.face_down_form(obj), Some(form));
        assert_eq!(state.turn_face_up_cost(obj), cost);
        assert!(
            state
                .validate_face_down_turn_face_up(&catalog, actor, obj, form, Some(&meta))
                .is_ok()
        );
        assert!(
            state
                .validate_face_down_turn_face_up(&catalog, SeatId(1), obj, form, Some(&meta))
                .is_err()
        );
    }
}

#[test]
fn exile_designations_madness_foretell_plot_enforce_orientation_and_turn_timing() {
    use super::ExileDesignationKind;
    use super::PlayPermissionDuration;

    assert_eq!(
        ExileDesignationKind::Madness.duration(),
        PlayPermissionDuration::WhileSuspended
    );
    assert_eq!(
        ExileDesignationKind::Foretell.duration(),
        PlayPermissionDuration::WhileForetold
    );
    assert_eq!(
        ExileDesignationKind::Plot.duration(),
        PlayPermissionDuration::WhilePlotted
    );
    assert!(!ExileDesignationKind::Madness.expects_face_down());
    assert!(ExileDesignationKind::Foretell.expects_face_down());
    assert!(!ExileDesignationKind::Plot.expects_face_down());
    assert!(ExileDesignationKind::Foretell.persists_while_exiled());
    assert!(ExileDesignationKind::Plot.persists_while_exiled());
    assert!(!ExileDesignationKind::Foretell.expires_at_cleanup());

    let mut state = match_state(921, 2);
    let alice = SeatId(0);
    let bob = SeatId(1);
    let madness_card = add(&mut state, alice, alice, Zone::Exile, false);
    let foretell_card = add(&mut state, alice, alice, Zone::Exile, false);
    let plot_card = add(&mut state, alice, alice, Zone::Exile, false);

    // Requires active turn (turn_sequence > 0).
    assert!(
        state
            .mark_exile_designation(alice, madness_card, ExileDesignationKind::Madness)
            .is_err()
    );

    state.scheduler.turn.number = 1;
    state.begin_player_turn(alice).unwrap();

    // Foretell requires face-down; Madness & Plot require face-up.
    assert!(
        state
            .mark_exile_designation(alice, foretell_card, ExileDesignationKind::Foretell)
            .is_err()
    );
    state.object_mut(foretell_card).unwrap().face_down = true;
    assert!(
        state
            .mark_exile_designation(alice, foretell_card, ExileDesignationKind::Plot)
            .is_err()
    );
    assert!(
        state
            .mark_exile_designation(bob, madness_card, ExileDesignationKind::Madness)
            .is_err()
    );

    state
        .mark_exile_designation(alice, madness_card, ExileDesignationKind::Madness)
        .unwrap();
    state
        .mark_exile_designation(alice, foretell_card, ExileDesignationKind::Foretell)
        .unwrap();
    state
        .mark_exile_designation(alice, plot_card, ExileDesignationKind::Plot)
        .unwrap();

    // Duplicate designation on the same object fails closed.
    assert!(
        state
            .mark_exile_designation(alice, madness_card, ExileDesignationKind::Plot)
            .is_err()
    );

    assert!(state.has_live_madness(alice, madness_card));
    assert!(!state.has_live_foretold(alice, foretell_card));
    assert!(!state.has_live_plotted(alice, plot_card));
    assert_eq!(
        state.exile_designation(foretell_card).unwrap().kind,
        ExileDesignationKind::Foretell
    );

    // On a later turn, Foretell and Plot become live.
    state.scheduler.turn.number = 2;
    state.begin_player_turn(bob).unwrap();
    assert!(state.has_live_foretold(alice, foretell_card));
    assert!(state.has_live_plotted(alice, plot_card));

    // Clearing or moving out of exile drops the designation.
    assert!(state.clear_exile_designation(madness_card).is_some());
    assert!(!state.has_live_madness(alice, madness_card));
    let moved_plot = state
        .move_object(plot_card, Zone::Stack, Some(alice))
        .unwrap();
    assert!(!state.has_live_plotted(alice, plot_card));
    assert!(state.exile_designation(moved_plot).is_none());
}

#[test]
fn linked_exile_validates_schema_v6_and_scoped_draining() {
    use super::{ExileLink, ExileLinkLifetime};
    use crate::game::events::{self, EventKind};

    let (v3_catalog, _) = admission_catalogs();
    let v6_catalog = v6_test_catalog();
    let mut state = match_state(922, 2);
    let alice = SeatId(0);
    let bob = SeatId(1);
    let source = add(&mut state, alice, alice, Zone::Battlefield, false);
    let exiled_victim = add(&mut state, bob, bob, Zone::Battlefield, false);
    let moved = state.move_object(exiled_victim, Zone::Exile, None).unwrap();
    let arrival_event = events::emit(
        &mut state,
        EventKind::ZoneChanged {
            from: Some(exiled_victim),
            origin: Zone::Battlefield,
            to: Some(moved),
            destination: Zone::Exile,
            entry: None,
            details: None,
        },
    )
    .unwrap();
    state.exile_links.push(ExileLink {
        source,
        subject: moved,
        arrival_event,
        lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
    });

    assert!(matches!(
        state.validate_exile_links(&v3_catalog),
        Err(StateError::InvalidSnapshot(_))
    ));
    state.validate_exile_links(&v6_catalog).unwrap();

    // Lifetime-scoped drain leaves other lifetimes intact.
    let second = add(&mut state, bob, bob, Zone::Exile, false);
    let second_event = events::emit(
        &mut state,
        EventKind::ZoneChanged {
            from: None,
            origin: Zone::Library,
            to: Some(second),
            destination: Zone::Exile,
            entry: None,
            details: None,
        },
    )
    .unwrap();
    state.exile_links.push(ExileLink {
        source,
        subject: second,
        arrival_event: second_event,
        lifetime: ExileLinkLifetime::LinkedSourceEffect,
    });
    let drained =
        state.drain_exile_links_for_source(source, ExileLinkLifetime::ReturnOnSourceDeparture);
    assert_eq!(drained.len(), 1);
    assert_eq!(drained[0].subject, moved);
    assert!(state.has_exile_links_for_source(source, ExileLinkLifetime::LinkedSourceEffect));
    assert!(!state.has_exile_links_for_source(source, ExileLinkLifetime::ReturnOnSourceDeparture));
}

#[test]
fn player_counters_poison_energy_exp_rad_track_timestamps_under_v6() {
    use super::PlayerCounterName;
    use crate::game::rules_profile::RulesProfile;

    let mut state = match_state(923, 2);
    state.config.rules_profile = RulesProfile::for_catalog_schema(6);
    let alice = SeatId(0);
    let poison = PlayerCounterName::poison();
    let energy = PlayerCounterName::energy();
    let exp = PlayerCounterName::experience();
    let rad = PlayerCounterName::rad();

    assert!(poison.is_dedicated_field() && poison.is_lethal_at_ten());
    assert!(energy.is_dedicated_field() && !energy.is_lethal_at_ten());
    assert!(!exp.is_dedicated_field() && exp.is_known_player_counter());
    assert!(!rad.is_dedicated_field() && rad.is_known_player_counter());

    state.add_player_counters(alice, &poison, 2).unwrap();
    state.add_player_counters(alice, &energy, 3).unwrap();
    state.add_player_counters(alice, &exp, 1).unwrap();
    state.add_player_counters(alice, &rad, 4).unwrap();
    let ts_poison = state.player_counter_timestamp(alice, &poison).unwrap().unwrap();
    let ts_rad = state.player_counter_timestamp(alice, &rad).unwrap().unwrap();
    assert!(ts_rad > ts_poison);
    assert_eq!(state.player_poison(alice).unwrap(), 2);
    assert_eq!(state.player_energy(alice).unwrap(), 3);
    assert_eq!(state.player_experience(alice).unwrap(), 1);
    assert_eq!(state.player_rad(alice).unwrap(), 4);
    assert_eq!(state.all_player_counters(alice).unwrap().len(), 4);

    // Removing all rad clears its timestamp; stale batch leaves state unchanged.
    assert_eq!(state.remove_player_counters(alice, &rad, 10).unwrap(), 4);
    assert_eq!(state.player_counter_timestamp(alice, &rad).unwrap(), None);
    let before = state.clone();
    assert!(
        state
            .commit_player_counter_transitions(&[super::PlayerCounterTransition {
                seat: alice,
                counter: exp.clone(),
                before: 99,
                after: 100,
            }])
            .is_err()
    );
    assert_eq!(state, before);
}

#[test]
fn goad_expiry_tracks_independent_goaders_and_survives_snapshot_roundtrip() {
    use super::{GoadDesignation, GoadExpiry};
    use crate::game::events::EventId;

    let mut state = match_state(924, 3);
    let alice = SeatId(0);
    let bob = SeatId(1);
    let carol = SeatId(2);
    let creature = add(&mut state, carol, carol, Zone::Battlefield, false);

    state.object_mut(creature).unwrap().goad_designations.extend([
        GoadDesignation {
            goader: alice,
            expiry: GoadExpiry::NextTurn { turns_begun: 1 },
            created: EventId(1),
        },
        GoadDesignation {
            goader: bob,
            expiry: GoadExpiry::RestOfGame,
            created: EventId(2),
        },
    ]);
    let saved = serde_json::to_vec(&state).unwrap();
    let mut restored: State = serde_json::from_slice(&saved).unwrap();
    assert!(restored.is_goaded_by(creature, alice));
    assert!(restored.is_goaded_by(creature, bob));

    assert!(restored.begin_player_turn(carol).unwrap().is_empty());
    assert_eq!(restored.begin_player_turn(alice).unwrap(), vec![creature]);
    assert!(!restored.is_goaded_by(creature, alice));
    assert!(restored.is_goaded_by(creature, bob));
    assert!(restored.begin_player_turn(bob).unwrap().is_empty());
    assert!(restored.is_goaded_by(creature, bob));
}

#[test]
fn schema_below_six_returns_state_error_unsupported_on_v6_object_forms() {
    use super::{CopiedTokenForm, FaceDownForm};

    let (v3_catalog, _) = admission_catalogs();
    assert!(v3_catalog.schema_version() < 6);
    let mut state = match_state(925, 2);
    let alice = SeatId(0);
    let permanent = add_defined(&mut state, COMMANDER, alice, alice, Zone::Battlefield);
    let graveyard_card = add_defined(&mut state, COMMANDER, alice, alice, Zone::Graveyard);

    assert!(matches!(
        state.validate_face_down_entry(
            &v3_catalog,
            state.object(permanent).unwrap(),
            FaceDownForm::Morph,
            None,
        ),
        Err(StateError::Unsupported(_))
    ));
    assert!(matches!(
        state.install_face_down_form(&v3_catalog, permanent, FaceDownForm::Disguise, None),
        Err(StateError::Unsupported(_))
    ));
    assert!(matches!(
        state.validate_face_down_turn_face_up(
            &v3_catalog,
            alice,
            permanent,
            FaceDownForm::Morph,
            None,
        ),
        Err(StateError::Unsupported(_))
    ));
    assert!(matches!(
        state.create_copied_token(
            &v3_catalog,
            alice,
            alice,
            CopiedTokenForm {
                definition: COMMANDER.into(),
                source: graveyard_card,
                additional_type: None,
                exception: None,
            },
        ),
        Err(StateError::Unsupported(_))
    ));
}
