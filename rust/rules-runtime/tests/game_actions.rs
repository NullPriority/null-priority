#![cfg(feature = "native-game")]

#[path = "game_actions/x_destroy.rs"]
mod x_destroy;

use std::sync::Arc;

use _np_rules_native::game::{
    Catalog, Game,
    events::EventKind,
    scheduler::stack,
    state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone},
    wire::{
        Action, ChoiceInput, ChoiceValue, Command, ErrorCode, ManaModeId, Selection, Target, Viewer,
    },
};

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn choose(slot: &str, value: ChoiceValue) -> ChoiceInput {
    ChoiceInput {
        slot: slot.into(),
        values: vec![value],
    }
}

fn command(
    game: &Game,
    actor: SeatId,
    accept: impl Fn(&Action) -> bool,
    choices: Vec<ChoiceInput>,
) -> Command {
    let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| accept(&offer.action))
        .unwrap_or_else(|| {
            panic!(
                "No requested action is offered for {actor:?}: {:?}",
                decision.offers
            )
        });
    Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection { choices },
    }
}

fn source(game: &Game, card: &str) -> ObjectRef {
    let snapshot = game.snapshot();
    snapshot
        .state()
        .cards()
        .find(|object| object.definition == card)
        .unwrap()
        .reference()
}

fn apply(game: &mut Game, journal: &mut Vec<Command>, command: Command) -> Vec<EventKind> {
    let transition = game.submit(&command).unwrap();
    journal.push(command);
    transition
        .events
        .into_iter()
        .map(|event| event.kind)
        .collect()
}

fn pass(game: &mut Game, journal: &mut Vec<Command>, actor: SeatId) {
    let next = command(game, actor, |action| *action == Action::Pass, Vec::new());
    apply(game, journal, next);
}

#[test]
#[ignore = "requires the strict V6 temporary Improvise grant pack"]
fn expanded_improvise_grant_survives_restore_and_pays_only_one_committed_spell() {
    use _np_rules_native::game::artifacts::instruction::{CastBenefit, Operation};
    let catalog = owner_choice_catalog();
    let archway = owner_choice_card(&catalog,"Archway of Innovation",A,Zone::Battlefield);
    let island = owner_choice_card(&catalog,"Island",A,Zone::Battlefield);
    let helper = owner_choice_card(&catalog,"Ornithopter",A,Zone::Battlefield);
    let first = owner_choice_card(&catalog,"Sol Ring",A,Zone::Hand);
    let second = owner_choice_card(&catalog,"Mind Stone",A,Zone::Hand);
    let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
        game_id:"ordinary-improvise-grant".into(), seed:21, first_player:A,
        config:GameConfig::default(),
        players:["A","B"].into_iter().map(|label| FixturePlayer { label:label.into(), life:40 }).collect(),
        cards:vec![
            archway.clone(), island.clone(), helper.clone(), first.clone(), second.clone(),
            owner_choice_card(&catalog, "Plains", A, Zone::Battlefield),
            owner_choice_card(&catalog, "Swamp", A, Zone::Battlefield),
        ],
    }).unwrap();
    let archway_ref = source(&game,&archway.definition);
    let artifact = source(&game,&helper.definition);
    let first_spell = source(&game,&first.definition);
    let second_spell = source(&game,&second.definition);
    let island_ref = source(&game, &island.definition);
    let grant = |action: &Action| matches!(action, Action::Activate { source, ability }
        if *source == archway_ref && catalog.ability(ability).is_some_and(|definition|
            matches!(definition.instructions.as_slice(),
                [Operation::GrantCastBenefits { benefits }] if benefits == &[CastBenefit::Improvise])));
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let window = decision.offers.iter().find(|offer| grant(&offer.action)).unwrap();
    let sources = window.choices.iter().find(|slot| slot.id == "mana_sources").unwrap();
    let blue = sources.options.iter().find(|value| matches!(value,
        ChoiceValue::ManaSource { source, .. } | ChoiceValue::ManaSourceMode { source, .. }
            if *source == island_ref)).unwrap().clone();
    let activate = command(&game, A, grant, offered_manual_mana(window, vec![blue]));
    let mut tape = Vec::new();
    apply(&mut game,&mut tape,activate);
    pass(&mut game,&mut tape,A);
    pass(&mut game,&mut tape,B);
    game = Game::restore(catalog,game.snapshot()).unwrap();
    let cast = |action: &Action| matches!(action, Action::Cast { source, .. } if *source == first_spell);
    let invalid = command(&game,A,cast,vec![choose("improvise_tap",
        ChoiceValue::CostObject { object:archway_ref })]);
    let before = game.snapshot();
    assert!(game.submit(&invalid).is_err());
    assert_eq!(game.snapshot(),before);
    let legal = command(&game,A,cast,vec![choose("improvise_tap",
        ChoiceValue::CostObject { object:artifact })]);
    let events = apply(&mut game,&mut tape,legal);
    assert!(events.iter().any(|event| matches!(event,EventKind::SpellCast { seat:A,.. })));
    assert!(game.snapshot().state().object(artifact).unwrap().tapped);
    pass(&mut game, &mut tape, A);
    pass(&mut game, &mut tape, B);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let next_cast = decision.offers.iter().find(|offer|
        matches!(&offer.action, Action::Cast { source, .. } if *source == second_spell))
        .expect("the next spell is affordable with the untapped lands");
    assert!(!next_cast.choices.iter().any(|slot| slot.id == "improvise_tap"));
}

#[test]
#[ignore = "requires the strict V6 temporary Cascade grant pack"]
fn expanded_temporary_cascade_waits_for_matching_cast_after_restore() {
    use _np_rules_native::game::events::TriggerContext;
    let catalog = owner_choice_catalog();
    let apostle = owner_choice_card(&catalog,"Dark Apostle",A,Zone::Battlefield);
    let creature = owner_choice_card(&catalog,"Ornithopter",A,Zone::Hand);
    let artifact = owner_choice_card(&catalog,"Mind Stone",A,Zone::Hand);
    let mut cards = vec![apostle.clone(),creature.clone(),artifact.clone()];
    cards.extend((0..6).map(|_| owner_choice_card(&catalog,"Swamp",A,Zone::Battlefield)));
    let mut game = Game::from_checked_fixture(catalog.clone(),Fixture {
        game_id:"temporary-cascade-next-noncreature".into(), seed:23, first_player:A,
        config:GameConfig::default(),
        players:["A","B"].into_iter().map(|label| FixturePlayer { label:label.into(),life:40 }).collect(),
        cards,
    }).unwrap();
    let source_ref = source(&game,&apostle.definition);
    let creature_ref = source(&game,&creature.definition);
    let artifact_ref = source(&game,&artifact.definition);
    let grant = |action: &Action| matches!(action,Action::Activate { source,.. } if *source == source_ref);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision.offers.iter().find(|offer| grant(&offer.action)).unwrap();
    let sources = offer.choices.iter().find(|slot| slot.id == "mana_sources").unwrap();
    let with_funding = |count| vec![
        choose("payment", ChoiceValue::Option { id: "manual".into() }),
        ChoiceInput {
            slot: sources.id.clone(), values: sources.options.iter().take(count).cloned().collect(),
        },
    ];
    let underpaid = command(&game, A, grant, with_funding(2));
    let activation = command(&game, A, grant, with_funding(3));
    let before = game.snapshot();
    assert!(game.submit(&underpaid).is_err());
    assert_eq!(game.snapshot(), before);

    let mut tape = Vec::new();
    apply(&mut game,&mut tape,activation);
    assert!(game.snapshot().state().object(source_ref).unwrap().tapped);
    pass(&mut game,&mut tape,A);
    let resolve = command(&game, B, |action| *action == Action::Pass, Vec::new());
    let resolved = apply(&mut game, &mut tape, resolve);
    assert!(resolved.iter().any(|event| matches!(event,
        EventKind::SpellModifiersGranted { controller: A, benefits, .. }
            if benefits.as_slice() == [_np_rules_native::game::artifacts::instruction::CastBenefit::NoncreatureCascade]
    )));
    let is_cascade = |event: &EventKind| matches!(event, EventKind::TriggerDiscovered { occurrence }
        if matches!(occurrence.context, TriggerContext::Cascade { .. }));
    let creature_cast = command(&game,A,
        |action| matches!(action,Action::Cast { source,.. } if *source == creature_ref),vec![]);
    assert!(!apply(&mut game,&mut tape,creature_cast).iter().any(is_cascade));
    pass(&mut game,&mut tape,A);
    pass(&mut game,&mut tape,B);
    game = Game::restore(catalog,game.snapshot()).unwrap();
    let is_artifact_cast = |action: &Action| matches!(action,Action::Cast { source,.. } if *source == artifact_ref);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision.offers.iter().find(|offer| is_artifact_cast(&offer.action)).unwrap();
    let sources = offer.choices.iter().find(|slot| slot.id == "mana_sources").unwrap();
    let cast = command(&game, A, is_artifact_cast, vec![
        choose("payment", ChoiceValue::Option { id: "manual".into() }),
        ChoiceInput {
            slot: sources.id.clone(), values: sources.options.iter().take(2).cloned().collect(),
        },
    ]);
    assert_eq!(apply(&mut game,&mut tape,cast).iter().filter(|event| is_cascade(event)).count(),1);
}

fn capture_actions_field_case(name:&str, observed:&serde_json::Value) {
    let Some(directory)=std::env::var_os("NP_NATIVE_FIELD_EVIDENCE_DIR") else { return };
    let path=std::path::PathBuf::from(directory).join(name);
    let file=std::fs::OpenOptions::new().create_new(true).write(true).open(&path)
        .unwrap_or_else(|error|panic!("reserve {}: {error}",path.display()));
    let mut output=std::io::BufWriter::new(file);
    serde_json::to_writer_pretty(&mut output, observed)
        .unwrap_or_else(|error|panic!("write {}: {error}",path.display()));
    std::io::Write::flush(&mut output).unwrap_or_else(|error|panic!("flush {}: {error}",path.display()));
}

fn owner_choice_card(catalog: &Catalog, name: &str, owner: SeatId, zone: Zone) -> FixtureCard {
    FixtureCard {
        definition: catalog.cards().find(|card| card.name == name).unwrap().id.clone(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    }
}

fn owner_choice_catalog() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V6").expect("strict V6 selection catalog");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

fn owner_choice_fixture(catalog: Arc<Catalog>, cards: Vec<FixtureCard>) -> Game {
    Game::from_checked_fixture(catalog, Fixture {
        game_id: "public-resolution-owner-choices".into(),
        seed: 29,
        first_player: A,
        config: GameConfig::default(),
        players: ["Alice", "Bob", "Carol"].map(|label| FixturePlayer {
            label: label.into(),
            life: 40,
        }).into(),
        cards,
    }).unwrap()
}

fn offered_manual_mana(
    offer: &_np_rules_native::game::wire::Offer,
    sources: Vec<ChoiceValue>,
) -> Vec<ChoiceInput> {
    let payment = offer.choices.iter().find(|slot| slot.id == "payment")
        .expect("the mana payment method is offered");
    let manual = ChoiceValue::Option { id: "manual".into() };
    assert!(payment.options.contains(&manual));
    let funding = offer.choices.iter().find(|slot| slot.id == "mana_sources")
        .expect("manual mana sources are offered");
    assert!(!sources.is_empty());
    assert!(sources.iter().all(|source| funding.options.contains(source)));
    vec![
        choose(&payment.id, manual),
        ChoiceInput { slot: funding.id.clone(), values: sources },
    ]
}

fn expansion_cast_with_funding(game: &Game, spell: ObjectRef, mut choices: Vec<ChoiceInput>) -> Command {
    let is_cast = |action: &Action| matches!(action, Action::Cast { source, .. } if *source == spell);
    let view = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = view.offers.iter().find(|offer| is_cast(&offer.action)).unwrap();
    let funding = offer.choices.iter().find(|slot| slot.id == "mana_sources")
        .expect("the fixture funds the cast from offered sources");
    choices.extend(offered_manual_mana(offer, funding.options.clone()));
    command(game, A, is_cast, choices)
}

#[test]
#[ignore = "requires the expanded strict V6 bounce pack in NP_NATIVE_GAME_PACK_V6"]
fn modal_bounce_announces_two_distinct_creatures_and_replays_owner_returns() {
    let catalog = owner_choice_catalog();
    let card = |name, owner, zone| owner_choice_card(&catalog, name, owner, zone);
    let c = SeatId(2);
    let spell = card("Read the Tides", A, Zone::Hand);
    let first = card("Grizzly Bears", B, Zone::Battlefield);
    let second = card("Llanowar Elves", c, Zone::Battlefield);
    let mut cards = vec![spell.clone(), first.clone(), second.clone()];
    cards.extend((0..6).map(|_| card("Island", A, Zone::Battlefield)));
    let mut game = owner_choice_fixture(catalog.clone(), cards);
    let source_ref = source(&game, &spell.definition);
    let first = source(&game, &first.definition);
    let second = source(&game, &second.definition);
    let value = |object| ChoiceValue::Target { target: Target::Object { object } };
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision.offers.iter().find(|offer|
        matches!(&offer.action, Action::Cast { source, .. } if *source == source_ref)).unwrap();
    let mode = offer.choices.iter().find(|slot| slot.id == "mode").unwrap();
    let bounce = ChoiceValue::Option { id: "mode_1".into() };
    assert!(mode.options.contains(&bounce));
    let targets = offer.choices.iter().find(|slot| slot.id == "mode_1_target_group_0").unwrap();
    assert_eq!((targets.min, targets.max), (0, 2));
    assert!(targets.options.contains(&value(first)) && targets.options.contains(&value(second)));
    let mut cast = expansion_cast_with_funding(&game, source_ref, vec![
        choose(&mode.id, bounce),
        ChoiceInput { slot: targets.id.clone(), values: vec![value(first), value(first)] },
    ]);
    let before = game.snapshot();
    assert_eq!(game.submit(&cast).unwrap_err().code, ErrorCode::InvalidSelection);
    assert_eq!(game.snapshot(), before);
    cast.selection.choices[1].values[1] = value(second);
    let mut tape = Vec::new();
    apply(&mut game, &mut tape, cast);
    let saved = game.snapshot();
    let mut replay = Game::restore(catalog, saved).unwrap();
    for seat in [A, B, c] {
        let cmd = command(&game, seat, |action| *action == Action::Pass, vec![]);
        assert_eq!(apply(&mut game, &mut tape, cmd.clone()), apply(&mut replay, &mut Vec::new(), cmd));
    }
    assert_eq!(game.snapshot(), replay.snapshot());
    assert!(game.trusted_state().objects_in(B, Zone::Hand).contains(&first.id));
    assert!(game.trusted_state().objects_in(c, Zone::Hand).contains(&second.id));
}

fn advance_turn_without_combat(game: &mut Game, tape: &mut Vec<Command>) {
    let actor = game.decision_owner().expect("turn advancement has an actor");
    let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
    if decision.offers.iter().any(|offer| offer.action == Action::Pass) {
        pass(game, tape, actor);
        return;
    }
    let offer = decision.offers.iter().find(|offer| {
        matches!(offer.action, Action::DeclareAttackers | Action::DeclareBlockers)
            && offer.choices.iter().all(|slot| slot.min == 0)
    }).expect("the turn driver may declare an empty combat");
    let next = command(game, actor, |action| *action == offer.action, vec![]);
    apply(game, tape, next);
}

#[test]
#[ignore = "requires the expanded strict V6 reveal pack in NP_NATIVE_GAME_PACK_V6"]
fn blessed_upkeep_reveal_gains_once_and_drains_each_live_opponent() {
    let catalog = owner_choice_catalog();
    let card = |name, owner, zone| owner_choice_card(&catalog, name, owner, zone);
    let c = SeatId(2);
    let prophet = card("Twilight Prophet", A, Zone::Battlefield);
    let revealed = card("Grizzly Bears", A, Zone::Library);
    let tenth = card("Plains", A, Zone::Hand);
    let mut cards = vec![prophet.clone(), revealed.clone(), tenth.clone(),
        card("Island", B, Zone::Library), card("Forest", c, Zone::Library)];
    cards.extend((0..8).map(|_| card("Island", A, Zone::Battlefield)));
    let mut game = owner_choice_fixture(catalog.clone(), cards);
    let bears = source(&game, &revealed.definition);
    let land = source(&game, &tenth.definition);
    let mut tape = Vec::new();
    assert!(!game.trusted_state().has_citys_blessing(A));
    let play = command(&game, A, |action|
        matches!(action, Action::PlayLand { source } if *source == land), vec![]);
    apply(&mut game, &mut tape, play);
    assert!(game.trusted_state().has_citys_blessing(A));
    assert!(!game.trusted_state().has_citys_blessing(B));
    assert!(!game.trusted_state().has_citys_blessing(c));
    for _ in 0..160 {
        if stack(game.trusted_state()).last().is_some_and(|entry| entry.object.program.card == prophet.definition) {
            break;
        }
        advance_turn_without_combat(&mut game, &mut tape);
    }
    assert!(game.trusted_state().has_citys_blessing(A));
    assert!(stack(game.trusted_state()).last().is_some_and(|entry| entry.object.program.card == prophet.definition));
    let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
    for _ in 0..3 {
        let seat = game.decision_owner().unwrap();
        let cmd = command(&game, seat, |action| *action == Action::Pass, vec![]);
        assert_eq!(apply(&mut game, &mut tape, cmd.clone()), apply(&mut replay, &mut Vec::new(), cmd));
    }
    assert_eq!(game.snapshot(), replay.snapshot());
    assert!(game.trusted_state().objects_in(A, Zone::Hand).contains(&bears.id));
    for (seat, total) in [(A, 42), (B, 38), (c, 38)] {
        assert_eq!(game.trusted_state().player(seat).unwrap().life, total);
    }
}

#[test]
#[ignore = "requires the strict V6 defending reveal pack in NP_NATIVE_GAME_PACK_V6"]
fn attacking_reveal_uses_only_the_actual_defenders_library() {
    use _np_rules_native::game::combat::declaration_slot_id;
    let catalog = owner_choice_catalog();
    let card = |name, owner, zone| owner_choice_card(&catalog, name, owner, zone);
    let c = SeatId(2);
    for (top_name, destination) in [("Forest", Zone::Hand), ("Grizzly Bears", Zone::Library)] {
        let source_card = card("Goblin Guide", A, Zone::Battlefield);
        let own_top = card("Mountain", A, Zone::Library);
        let defender_top = card(top_name, B, Zone::Library);
        let third_top = card("Swamp", c, Zone::Library);
        let mut game = owner_choice_fixture(catalog.clone(), vec![
            source_card.clone(), own_top.clone(), defender_top.clone(), third_top.clone(),
        ]);
        let guide = source(&game, &source_card.definition);
        let target = source(&game, &defender_top.definition);
        let mut tape = Vec::new();
        advance_actions_case(&mut game, &mut tape, &Action::DeclareAttackers, None);
        let attack = command(&game, A, |action| *action == Action::DeclareAttackers, vec![
            choose(&declaration_slot_id(guide), ChoiceValue::Target {
                target: Target::Player { seat: B },
            }),
        ]);
        apply(&mut game, &mut tape, attack);
        let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let mut shown = false;
        for _ in 0..12 {
            let actor = game.decision_owner().unwrap();
            let next = command(&game, actor, |action| *action == Action::Pass, vec![]);
            let events = apply(&mut game, &mut tape, next.clone());
            assert_eq!(events, apply(&mut replay, &mut Vec::new(), next));
            if events.iter().any(|event| matches!(event, EventKind::LibraryTopRevealed {
                owner: B, object, ..
            } if *object == target)) {
                shown = true;
                break;
            }
        }
        assert!(shown);
        assert_eq!(game.snapshot(), replay.snapshot());
        assert_eq!(game.trusted_state().card(target.id).unwrap().zone, destination);
        for other in [&own_top.definition, &third_top.definition] {
            assert_eq!(game.trusted_state().object(source(&game, other)).unwrap().zone, Zone::Library);
        }
    }
}

#[test]
#[ignore = "requires the strict V6 revealed creature pack in NP_NATIVE_GAME_PACK_V6"]
fn revealed_noncreature_may_stay_but_revealed_creature_moves_without_a_prompt() {
    let catalog = owner_choice_catalog();
    let card = |name, owner, zone| owner_choice_card(&catalog, name, owner, zone);
    for (top_name, creature) in [("Grizzly Bears", true), ("Mountain", false)] {
        let nylea = card("Nylea, Keen-Eyed", A, Zone::Battlefield);
        let top = card(top_name, A, Zone::Library);
        let foreign = card("Island", B, Zone::Library);
        let mut cards = vec![nylea.clone(), top.clone(), foreign.clone()];
        cards.extend((0..3).map(|_| card("Forest", A, Zone::Battlefield)));
        let mut game = owner_choice_fixture(catalog.clone(), cards);
        let nylea_ref = source(&game, &nylea.definition);
        let top_ref = source(&game, &top.definition);
        let foreign_ref = source(&game, &foreign.definition);
        let is_activation = |action: &Action| matches!(action, Action::Activate { source, .. } if *source == nylea_ref);
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| is_activation(&offer.action)).unwrap();
        let funding = offer.choices.iter().find(|slot| slot.id == "mana_sources").unwrap();
        let activate = command(&game, A, is_activation, offered_manual_mana(offer, funding.options.clone()));
        let mut tape = Vec::new();
        apply(&mut game, &mut tape, activate);
        let mut shown = false;
        for seat in [A, B, SeatId(2)] {
            let cmd = command(&game, seat, |action| *action == Action::Pass, vec![]);
            shown |= apply(&mut game, &mut tape, cmd).iter().any(|event| matches!(event,
                EventKind::LibraryTopRevealed { owner: A, object, .. } if *object == top_ref));
        }
        assert!(shown);
        if creature {
            assert_eq!(game.trusted_state().card(top_ref.id).unwrap().zone, Zone::Hand);
            continue;
        }
        let held = game.snapshot();
        let wrong = choosing_objects(&game, A, &[foreign_ref]);
        assert_eq!(game.submit(&wrong).unwrap_err().code, ErrorCode::InvalidSelection);
        assert_eq!(game.snapshot(), held);
        let mut replay = Game::restore(catalog.clone(), held).unwrap();
        let keep = choosing_objects(&replay, A, &[]);
        apply(&mut replay, &mut Vec::new(), keep);
        assert_eq!(replay.trusted_state().object(top_ref).unwrap().zone, Zone::Library);
        let send = choosing_objects(&game, A, &[top_ref]);
        apply(&mut game, &mut tape, send);
        assert_eq!(game.trusted_state().card(top_ref.id).unwrap().zone, Zone::Graveyard);
    }
}

#[test]
#[ignore = "requires the strict V6 graveyard life-or-draw pack in NP_NATIVE_GAME_PACK_V6"]
fn graveyard_exile_uses_the_announced_cards_type_for_life_or_draw() {
    let catalog = owner_choice_catalog();
    let card = |name, owner, zone| owner_choice_card(&catalog, name, owner, zone);
    for (target_name, creature) in [("Grizzly Bears", true), ("Mountain", false)] {
        let spell = card("Cling to Dust", A, Zone::Hand);
        let grave = card(target_name, B, Zone::Graveyard);
        let library = card("Island", A, Zone::Library);
        let mut game = owner_choice_fixture(catalog.clone(), vec![
            spell.clone(), grave.clone(), library.clone(), card("Swamp", A, Zone::Battlefield),
        ]);
        let spell_ref = source(&game, &spell.definition);
        let grave_ref = source(&game, &grave.definition);
        let top = source(&game, &library.definition);
        let cast = expansion_cast_with_funding(&game, spell_ref, vec![choose("target_0",
            ChoiceValue::Target { target: Target::Object { object: grave_ref } },
        )]);
        let mut tape = Vec::new();
        apply(&mut game, &mut tape, cast);
        let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        for seat in [A, B, SeatId(2)] {
            let cmd = command(&game, seat, |action| *action == Action::Pass, vec![]);
            assert_eq!(apply(&mut game, &mut tape, cmd.clone()), apply(&mut replay, &mut Vec::new(), cmd));
        }
        assert_eq!(game.snapshot(), replay.snapshot());
        assert_eq!(game.trusted_state().card(grave_ref.id).unwrap().zone, Zone::Exile);
        assert_eq!(game.trusted_state().player(A).unwrap().life, if creature { 43 } else { 40 });
        assert_eq!(game.trusted_state().card(top.id).unwrap().zone, if creature { Zone::Library } else { Zone::Hand });
    }
}

#[test]
#[ignore = "requires the strict V6 independent counter-clause pack in NP_NATIVE_GAME_PACK_V6"]
fn grouped_counter_clauses_allow_one_artifact_creature_in_both_roles() {
    let catalog = owner_choice_catalog();
    let card = |name, owner, zone| owner_choice_card(&catalog, name, owner, zone);
    let vector = card("Filigree Vector", A, Zone::Hand);
    let ability = catalog.card(&vector.definition).unwrap().abilities.iter()
        .find(|ability| matches!(ability.instructions.as_slice(), [
            _np_rules_native::game::artifacts::Operation::PlaceCounterKindsOnAnnouncedGroups { .. }
        ])).expect("Filigree Vector has its authored grouped-counter trigger").id.clone();
    let choose_targets = Action::ChooseTriggerTargets { ability };
    let artifact_creature = card("Solemn Simulacrum", B, Zone::Battlefield);
    let mut cards = vec![vector.clone(), artifact_creature.clone()];
    cards.extend((0..4).map(|_| card("Plains", A, Zone::Battlefield)));
    let mut game = owner_choice_fixture(catalog.clone(), cards);
    let vector = source(&game, &vector.definition);
    let recipient = source(&game, &artifact_creature.definition);
    let mut tape = Vec::new();
    let cast = expansion_cast_with_funding(&game, vector, vec![]);
    apply(&mut game, &mut tape, cast);
    advance_actions_case(&mut game, &mut tape, &choose_targets, Some("target_group_0"));
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision.offers.iter().find(|offer| offer.action == choose_targets).unwrap();
    let value = ChoiceValue::Target { target: Target::Object { object: recipient } };
    for id in ["target_group_0", "target_group_1"] {
        let slot = offer.choices.iter().find(|slot| slot.id == id).unwrap();
        assert!(slot.options.contains(&value));
    }
    let mut declaration = command(&game, A, |action| *action == choose_targets, vec![
        ChoiceInput { slot: "target_group_0".into(), values: vec![value.clone(), value.clone()] },
        choose("target_group_1", value),
    ]);
    let saved = game.snapshot();
    assert_eq!(game.submit(&declaration).unwrap_err().code, ErrorCode::InvalidSelection);
    assert_eq!(game.snapshot(), saved);
    declaration.selection.choices[0].values.pop();
    let mut replay = Game::restore(catalog, saved).unwrap();
    assert_eq!(apply(&mut game, &mut tape, declaration.clone()), apply(&mut replay, &mut Vec::new(), declaration));
    for seat in [A, B, SeatId(2)] {
        let cmd = command(&game, seat, |action| *action == Action::Pass, vec![]);
        assert_eq!(apply(&mut game, &mut tape, cmd.clone()), apply(&mut replay, &mut Vec::new(), cmd));
    }
    assert_eq!(game.snapshot(), replay.snapshot());
    assert_eq!(game.trusted_state().counter_count(recipient, "+1/+1").unwrap(), 1);
    assert_eq!(game.trusted_state().counter_count(recipient, "charge").unwrap(), 1);
}

#[test]
#[ignore = "requires the strict V6 paid group bounce pack in NP_NATIVE_GAME_PACK_V6"]
fn paid_any_number_bounce_revalidates_the_creature_sacrificed_at_cast() {
    let catalog = owner_choice_catalog();
    let card = |name, owner, zone| owner_choice_card(&catalog, name, owner, zone);
    let scapegoat = card("Scapegoat", A, Zone::Hand);
    let payment = card("Grizzly Bears", A, Zone::Battlefield);
    let other = card("Llanowar Elves", A, Zone::Battlefield);
    let foreign = card("Solemn Simulacrum", B, Zone::Battlefield);
    let mut game = owner_choice_fixture(catalog.clone(), vec![
        scapegoat.clone(), payment.clone(), other.clone(), foreign.clone(),
        card("Plains", A, Zone::Battlefield),
    ]);
    let spell = source(&game, &scapegoat.definition);
    let payment = source(&game, &payment.definition);
    let other = source(&game, &other.definition);
    let foreign = source(&game, &foreign.definition);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let pay = ChoiceValue::CostObject { object: payment };
    let cost = decision.offers.iter().find(|offer| matches!(offer.action,
        Action::Cast { source, .. } if source == spell)).unwrap().choices.iter()
        .find(|slot| slot.options.contains(&pay)).unwrap();
    let target = |object| ChoiceValue::Target { target: Target::Object { object } };
    let mut cast = expansion_cast_with_funding(&game, spell, vec![
        choose(&cost.id, pay),
        ChoiceInput { slot: "target_group_0".into(), values: vec![target(payment), target(foreign)] },
    ]);
    let initial = game.snapshot();
    assert!(game.submit(&cast).is_err());
    assert_eq!(game.snapshot(), initial);
    cast.selection.choices[1].values[1] = target(other);
    let mut tape = Vec::new();
    apply(&mut game, &mut tape, cast);
    assert_eq!(game.trusted_state().card(payment.id).unwrap().zone, Zone::Graveyard);
    let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
    for seat in [A, B, SeatId(2)] {
        let cmd = command(&game, seat, |action| *action == Action::Pass, vec![]);
        assert_eq!(apply(&mut game, &mut tape, cmd.clone()), apply(&mut replay, &mut Vec::new(), cmd));
    }
    assert_eq!(game.snapshot(), replay.snapshot());
    assert_eq!(game.trusted_state().card(other.id).unwrap().zone, Zone::Hand);
    assert_eq!(game.trusted_state().card(payment.id).unwrap().zone, Zone::Graveyard);
    assert_eq!(game.trusted_state().card(foreign.id).unwrap().zone, Zone::Battlefield);
}

fn choosing_objects(game: &Game, actor: SeatId, objects: &[ObjectRef]) -> Command {
    command(game, actor, |action| *action == Action::Choose, vec![ChoiceInput {
        slot: "selection_cards".into(),
        values: objects.iter().map(|&object| ChoiceValue::Target {
            target: Target::Object { object },
        }).collect(),
    }])
}

#[test]
#[ignore = "requires the strict V6 six-target bounce pack in NP_NATIVE_GAME_PACK_V6"]
fn six_target_bounce_keeps_distinct_slots_and_routes_to_owners() {
    let catalog = owner_choice_catalog();
    let card = |name, owner, zone| owner_choice_card(&catalog, name, owner, zone);
    let c = SeatId(2);
    let gale = card("Aether Gale", A, Zone::Hand);
    let bear = card("Grizzly Bears", B, Zone::Battlefield);
    let mut stolen = bear.clone();
    stolen.controller = A;
    let mut cards = vec![gale.clone(), stolen, bear.clone(), bear.clone()];
    cards.extend((0..3).map(|_| card("Grizzly Bears", c, Zone::Battlefield)));
    cards.extend((0..5).map(|_| card("Island", A, Zone::Battlefield)));
    let mut game = owner_choice_fixture(catalog.clone(), cards);
    let spell = source(&game, &gale.definition);
    let targets: Vec<_> = game.trusted_state().battlefield()
        .filter(|object| object.definition == bear.definition)
        .map(|object| (object.reference(), object.owner))
        .collect();
    assert_eq!(targets.len(), 6);
    let is_cast = |action: &Action| matches!(action, Action::Cast { source, .. } if *source == spell);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision.offers.iter().find(|offer| is_cast(&offer.action)).unwrap();
    let slot = offer.choices.iter().find(|slot| slot.id == "target_group_0").unwrap();
    assert_eq!((slot.min, slot.max), (6, 6));
    let choices = vec![ChoiceInput {
        slot: slot.id.clone(),
        values: targets.iter().map(|&(object, _)| ChoiceValue::Target {
            target: Target::Object { object },
        }).collect(),
    }];
    let valid = expansion_cast_with_funding(&game, spell, choices);
    let before = game.snapshot();
    let mut duplicate = valid.clone();
    let repeated = duplicate.selection.choices[0].values[0].clone();
    duplicate.selection.choices[0].values[5] = repeated;
    assert_eq!(game.submit(&duplicate).unwrap_err().code, ErrorCode::InvalidSelection);
    assert_eq!(game.snapshot(), before);
    let mut tape = Vec::new();
    apply(&mut game, &mut tape, valid);
    let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
    for seat in [A, B, c] {
        let next = command(&game, seat, |action| *action == Action::Pass, vec![]);
        assert_eq!(apply(&mut replay, &mut Vec::new(), next.clone()), apply(&mut game, &mut tape, next));
    }
    assert_eq!(game.snapshot(), replay.snapshot());
    for (object, owner) in targets {
        assert!(game.trusted_state().objects_in(owner, Zone::Hand).contains(&object.id));
    }
}

#[test]
#[ignore = "requires the strict V6 graveyard exile pack in NP_NATIVE_GAME_PACK_V6"]
fn targeted_graveyard_exile_binds_the_target_and_replays_only_the_chosen_move() {
    let catalog = owner_choice_catalog();
    let card = |name, seat, zone| owner_choice_card(&catalog, name, seat, zone);
    let source_card = card("Scrabbling Claws", A, Zone::Battlefield);
    let mut game = owner_choice_fixture(catalog.clone(), vec![
        source_card.clone(), card("Mountain", A, Zone::Graveyard),
        card("Forest", B, Zone::Graveyard), card("Island", B, Zone::Graveyard),
    ]);
    let claws = source(&game, &source_card.definition);
    let foreign = source(&game, &card("Mountain", A, Zone::Graveyard).definition);
    let first = source(&game, &card("Forest", B, Zone::Graveyard).definition);
    let second = source(&game, &card("Island", B, Zone::Graveyard).definition);
    let activate = command(&game, A, |action| matches!(action,
        Action::Activate { source, .. } if *source == claws
    ), vec![choose("target_0", ChoiceValue::Target { target: Target::Player { seat: B } })]);
    let mut tape = Vec::new();
    apply(&mut game, &mut tape, activate);
    advance_actions_case(&mut game, &mut tape, &Action::Choose, Some("selection_cards"));
    assert_eq!(game.decision_owner(), Some(B));
    assert!(game.observe(Viewer::Seat(A)).unwrap().decision.is_none());
    assert!(game.observe(Viewer::Seat(SeatId(2))).unwrap().decision.is_none());
    let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
    let slot = decision.offers.iter().flat_map(|offer| &offer.choices)
        .find(|choice| choice.id == "selection_cards").unwrap();
    assert_eq!((slot.min, slot.max, slot.options.len()), (1, 1, 2));
    let held = game.snapshot();
    for bad in [choosing_objects(&game, B, &[foreign]), choosing_objects(&game, B, &[])] {
        assert_eq!(game.submit(&bad).unwrap_err().code, ErrorCode::InvalidSelection);
        assert_eq!(game.snapshot(), held);
    }
    let good = choosing_objects(&game, B, &[second]);
    let bytes = serde_json::to_vec(&held).unwrap();
    let mut replay = Game::restore(catalog, serde_json::from_slice(&bytes).unwrap()).unwrap();
    let replay_events = apply(&mut replay, &mut Vec::new(), good.clone());
    assert_eq!(apply(&mut game, &mut tape, good), replay_events);
    assert_eq!(game.snapshot(), replay.snapshot());
    assert_eq!(game.trusted_state().card(second.id).unwrap().zone, Zone::Exile);
    for unchanged in [first, foreign] {
        assert_eq!(game.trusted_state().object(unchanged).unwrap().zone, Zone::Graveyard);
    }
}

#[test]
#[ignore = "requires the strict V6 top-reveal pack in NP_NATIVE_GAME_PACK_V6"]
fn upkeep_reveal_moves_top_card_before_its_mana_value_life_loss() {
    let catalog = owner_choice_catalog();
    let card = |name, owner, zone| owner_choice_card(&catalog, name, owner, zone);
    let trigger = card("Dark Confidant", A, Zone::Battlefield);
    let mut game = owner_choice_fixture(catalog.clone(), vec![
        trigger.clone(), card("Dark Confidant", A, Zone::Library),
        card("Island", B, Zone::Library), card("Forest", SeatId(2), Zone::Library),
    ]);
    let confidant = game.trusted_state().battlefield().find(|object|
        object.definition == trigger.definition).expect("Dark Confidant is on the battlefield").reference();
    let revealed = game.trusted_state().card(game.trusted_state().objects_in(A, Zone::Library)[0])
        .unwrap().reference();
    let mut tape = Vec::new();
    for _ in 0..160 {
        if stack(game.trusted_state()).last().is_some_and(|entry| entry.object.program.card == trigger.definition) {
            break;
        }
        advance_turn_without_combat(&mut game, &mut tape);
    }
    let held = game.snapshot();
    assert!(stack(held.state()).last().is_some_and(|entry| entry.object.program.card == trigger.definition));
    let mut replay = Game::restore(catalog, held).unwrap();
    let mut emitted = Vec::new();
    for _ in 0..3 {
        let actor = game.decision_owner().unwrap();
        let next = command(&game, actor, |action| *action == Action::Pass, vec![]);
        let replay_events = apply(&mut replay, &mut Vec::new(), next.clone());
        let actual = apply(&mut game, &mut tape, next);
        assert_eq!(actual, replay_events);
        emitted.extend(actual);
    }
    assert_eq!(game.snapshot(), replay.snapshot());
    assert_eq!(game.trusted_state().card(revealed.id).unwrap().zone, Zone::Hand);
    assert_eq!(game.trusted_state().player(A).unwrap().life, 38);
    let reveal = emitted.iter().position(|event| matches!(event, EventKind::LibraryTopRevealed {
        owner: A, object, ..
    } if *object == revealed)).unwrap();
    let moved = emitted.iter().position(|event| matches!(event, EventKind::ZoneChanged {
        origin: Zone::Library, destination: Zone::Hand, ..
    })).unwrap();
    let loss = emitted.iter().position(|event| matches!(event, EventKind::LifeLost {
        seat: A, amount: 2, source,
    } if source.object == Some(confidant))).unwrap();
    assert!(reveal < moved && moved < loss);
}

#[test]
#[ignore = "requires the strict V6 first-sacrifice pack in NP_NATIVE_GAME_PACK_V6"]
fn first_land_sacrifice_uses_turn_order_stops_on_acceptance_and_replays() {
    let catalog = owner_choice_catalog();
    let card = |name, owner, zone| owner_choice_card(&catalog, name, owner, zone);
    let c = SeatId(2);
    let source_card = card("Shivan Wumpus", A, Zone::Hand);
    let mut stolen = card("Forest", c, Zone::Battlefield);
    stolen.controller = B;
    let mut cards = vec![source_card.clone(), stolen.clone(), card("Island", c, Zone::Battlefield)];
    cards.extend((0..4).map(|_| card("Mountain", A, Zone::Battlefield)));
    let mut game = owner_choice_fixture(catalog.clone(), cards);
    let wumpus = source(&game, &source_card.definition);
    let land = source(&game, &stolen.definition);
    let foreign = source(&game, &card("Island", c, Zone::Battlefield).definition);
    let cast = expansion_cast_with_funding(&game, wumpus, vec![]);
    let mut tape = Vec::new();
    apply(&mut game, &mut tape, cast);
    advance_actions_case(&mut game, &mut tape, &Action::Choose, Some("selection_cards"));
    assert_eq!(game.decision_owner(), Some(A));
    let decline = choosing_objects(&game, A, &[]);
    apply(&mut game, &mut tape, decline);
    assert_eq!(game.decision_owner(), Some(B));
    assert!(game.observe(Viewer::Seat(c)).unwrap().decision.is_none());
    let held = game.snapshot();
    let wrong = choosing_objects(&game, B, &[foreign]);
    assert_eq!(game.submit(&wrong).unwrap_err().code, ErrorCode::InvalidSelection);
    assert_eq!(game.snapshot(), held);
    let good = choosing_objects(&game, B, &[land]);
    let mut foreign_pilot = good.clone();
    foreign_pilot.pilot = c;
    assert_eq!(game.submit(&foreign_pilot).unwrap_err().code, ErrorCode::ForeignPilot);
    let mut replay = Game::restore(catalog, held).unwrap();
    let replay_events = apply(&mut replay, &mut Vec::new(), good.clone());
    let events = apply(&mut game, &mut tape, good);
    assert_eq!(events, replay_events);
    assert_eq!(game.snapshot(), replay.snapshot());
    assert!(stack(game.trusted_state()).is_empty());
    assert_eq!(game.trusted_state().card(land.id).unwrap().zone, Zone::Graveyard);
    assert_eq!(game.trusted_state().object(foreign).unwrap().zone, Zone::Battlefield);
    assert_eq!(game.trusted_state().objects_in(A, Zone::Library).last(), Some(&wumpus.id));
    assert!(events.iter().any(|event| matches!(event, EventKind::ZoneChanged {
        from: Some(object), details: Some(details), ..
    } if *object == land && details.sacrificed)));
}

#[test]
#[ignore = "requires the frozen real-card V2 pack in NP_NATIVE_GAME_PACK_V2"]
fn real_chosen_and_fixed_mana_pay_counter_and_paid_activation_then_replay() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V2").expect("pinned mechanic pack path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, seat, zone, commander| FixtureCard {
        definition: id(name),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-paid-actions-real".into(),
            seed: 1229,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Jedit Ojanen", A, Zone::Command, true),
                card("Command Tower", A, Zone::Hand, false),
                card("Arcane Signet", A, Zone::Battlefield, false),
                card("Sol Ring", A, Zone::Battlefield, false),
                card("Mind Stone", A, Zone::Battlefield, false),
                card("Counterspell", A, Zone::Hand, false),
                card("Island", A, Zone::Library, false),
                card("Mountain", B, Zone::Battlefield, false),
                card("Lightning Bolt", B, Zone::Hand, false),
            ],
        },
    )
    .unwrap();
    let initial = game.snapshot();
    let mut journal = Vec::new();
    let next = command(
        &game,
        A,
        |action| matches!(action, Action::PlayLand { .. }),
        Vec::new(),
    );
    apply(&mut game, &mut journal, next);
    let ring = source(&game, &id("Sol Ring"));
    let next = command(
        &game,
        A,
        |action| matches!(action,Action::Activate{source,..} if *source==ring),
        Vec::new(),
    );
    assert!(
        apply(&mut game, &mut journal, next)
            .iter()
            .any(|event| matches!(event,
        EventKind::ManaProduced { source,bundle:[0,0,0,0,0,2],.. } if *source==ring))
    );
    pass(&mut game, &mut journal, A);
    let next = command(
        &game,
        B,
        |action| matches!(action, Action::Cast { .. }),
        vec![choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Player { seat: A },
            },
        )],
    );
    apply(&mut game, &mut journal, next);
    pass(&mut game, &mut journal, B);
    let bolt = stack(game.snapshot().state())[0].id;
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let counter = decision
        .offers
        .iter()
        .find(|offer| matches!(offer.action, Action::Cast { .. }))
        .unwrap();
    let tower = source(&game, &id("Command Tower"));
    let signet = source(&game, &id("Arcane Signet"));
    let source_options = &counter
        .choices
        .iter()
        .find(|slot| slot.id == "mana_sources")
        .unwrap()
        .options;
    let blue = |expected| {
        source_options.iter().find(|value| matches!(value,
        ChoiceValue::ManaSourceMode {source,mode:ManaModeId::Color(_np_rules_native::game::artifacts::ManaColor::Blue),..} if *source==expected
    )).unwrap().clone()
    };
    let choices = vec![
        choose(
            "payment",
            ChoiceValue::Option {
                id: "manual".into(),
            },
        ),
        ChoiceInput {
            slot: "mana_sources".into(),
            values: vec![blue(tower), blue(signet)],
        },
        choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Stack { stack: bolt },
            },
        ),
        choose("reserve_c", ChoiceValue::Number { value: 2 }),
    ];
    let next = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        choices,
    );
    let mut double = next.clone();
    double.selection.choices[1].values[1] = source_options.iter().find(|value| matches!(value,
        ChoiceValue::ManaSourceMode{source,mode:ManaModeId::Color(_np_rules_native::game::artifacts::ManaColor::White),..} if *source==tower
    )).unwrap().clone();
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&double).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());
    apply(&mut game, &mut journal, next);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(game.snapshot().state().player(A).unwrap().life, 40);
    assert_eq!(
        game.snapshot().state().player(A).unwrap().mana,
        [0, 0, 0, 0, 0, 2]
    );

    let stone = source(&game, &id("Mind Stone"));
    let next = command(
        &game,
        A,
        |action| matches!(action,Action::Activate { source,ability } if *source==stone && ability.ends_with(":ab2")),
        vec![
            choose(
                "payment",
                ChoiceValue::Option {
                    id: "manual".into(),
                },
            ),
            choose("reserve_c", ChoiceValue::Number { value: 1 }),
        ],
    );
    let events = apply(&mut game, &mut journal, next);
    assert!(events.iter().any(|event| matches!(event,EventKind::AbilityActivated{source,spent:[0,0,0,0,0,1],..} if *source==stone)));
    assert_eq!(game.snapshot().state().objects_in(A, Zone::Hand).len(), 0);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(game.snapshot().state().objects_in(A, Zone::Hand).len(), 1);
    assert_eq!(
        game.snapshot().state().card(stone.id).unwrap().zone,
        Zone::Graveyard
    );
    let final_bytes = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut replay = Game::restore(catalog, initial).unwrap();
    for command in journal {
        replay.submit(&command).unwrap();
    }
    assert_eq!(serde_json::to_vec(&replay.snapshot()).unwrap(), final_bytes);
}

#[test]
#[ignore = "requires the reviewed real-card V3 pack in NP_NATIVE_GAME_PACK_V3"]
fn real_priced_source_then_paid_sacrifice_uses_the_actual_departure_and_replays() {
    use _np_rules_native::game::artifacts::ManaColor;
    use _np_rules_native::game::wire::PaymentQuoteRequest;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("pinned M2.1 pack path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, zone| FixtureCard {
        definition: id(name),
        owner: A,
        controller: A,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-1-prices-real".into(),
            seed: 39,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Simic Signet", Zone::Battlefield),
                card("Llanowar Elves", Zone::Battlefield),
                card("Mountain", Zone::Battlefield),
                card("Fling", Zone::Hand),
            ],
        },
    )
    .unwrap();
    let start = game.snapshot();
    let stage = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let fling = source(&game, &id("Fling"));
    let signet = source(&game, &id("Simic Signet"));
    let elf = source(&game, &id("Llanowar Elves"));
    let mountain = source(&game, &id("Mountain"));
    let select = |action: &Action| matches!(action, Action::Cast {source,..} if *source==fling);
    let offer = stage
        .offers
        .iter()
        .find(|offer| select(&offer.action))
        .unwrap();
    let sources = &offer
        .choices
        .iter()
        .find(|slot| slot.id == "mana_sources")
        .unwrap()
        .options;
    let standard = |wanted| {
        sources
            .iter()
            .find(|value| {
                matches!(value,
                    ChoiceValue::ManaSourceMode {source,..} if *source==wanted
                )
            })
            .unwrap()
            .clone()
    };
    let paid = sources
        .iter()
        .find(|value| {
            matches!(value,ChoiceValue::PaidManaSource {
        source,input:ManaColor::Green,..
    } if *source==signet)
        })
        .unwrap()
        .clone();
    let choices = |funding| {
        vec![
            choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Player { seat: B },
                },
            ),
            choose("cost_0", ChoiceValue::CostObject { object: elf }),
            choose(
                "payment",
                ChoiceValue::Option {
                    id: "manual".into(),
                },
            ),
            choose("reserve_u", ChoiceValue::Number { value: 1 }),
            ChoiceInput {
                slot: "mana_sources".into(),
                values: funding,
            },
        ]
    };

    let read = game
        .quote_payment(
            Viewer::Seat(A),
            &PaymentQuoteRequest {
                expected_revision: stage.revision,
                decision_id: stage.id,
                offer_id: offer.id,
                prefix: Selection {
                    choices: choices(Vec::new()),
                },
            },
        )
        .unwrap();
    assert!(!read.can_finish);
    assert!(
        !read
            .next
            .iter()
            .find(|slot| slot.id == "mana_sources")
            .unwrap()
            .options
            .contains(&paid)
    );

    let bad = command(
        &game,
        A,
        select,
        choices(vec![paid.clone(), standard(elf), standard(mountain)]),
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    let error = game.submit(&bad).unwrap_err();
    assert_eq!(error.code, ErrorCode::InvalidSelection);
    let context = error.context.unwrap();
    assert_eq!(context.source, Some(signet));
    assert_eq!(context.slot.as_deref(), Some("mana_sources"));
    assert_eq!(context.controller, Some(A));
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());

    let valid = command(
        &game,
        A,
        select,
        choices(vec![standard(elf), paid, standard(mountain)]),
    );
    let mut journal = Vec::new();
    let events = apply(&mut game, &mut journal, valid);
    assert!(
        events
            .iter()
            .any(|event| matches!(event,EventKind::ManaProduced {
        source,bundle:[0,1,0,0,1,0],input_spent:Some([0,0,0,0,1,0]),..
    } if *source==signet))
    );
    assert_eq!(
        game.snapshot().state().player(A).unwrap().mana,
        [0, 1, 0, 0, 0, 0]
    );
    let held = game.snapshot();
    let receipt = stack(held.state())[0].paid_cost.as_ref().unwrap();
    assert_eq!(receipt.announced_source, fling);
    assert_eq!(receipt.objects.len(), 1);
    assert_eq!(receipt.objects[0].object, elf);
    assert_eq!(held.state().card(elf.id).unwrap().zone, Zone::Graveyard);

    let mut restored = Game::restore(catalog.clone(), held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    for action in &journal[1..] {
        restored.submit(action).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 39);
    let mut replay = Game::restore(catalog, start).unwrap();
    for action in journal {
        replay.submit(&action).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&replay.snapshot()).unwrap()
    );
}

#[test]
#[ignore = "requires the reviewed real-card V3 pack in NP_NATIVE_GAME_PACK_V3"]
fn real_thrill_only_discloses_and_discards_another_card_from_the_payers_hand() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("pinned M2.1 pack path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, seat, zone| FixtureCard {
        definition: id(name),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-1-thrill-real".into(),
            seed: 305,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Thrill of Possibility", A, Zone::Hand),
                card("Island", A, Zone::Hand),
                card("Lightning Bolt", B, Zone::Hand),
                card("Mountain", A, Zone::Battlefield),
                card("Forest", A, Zone::Battlefield),
                card("Plains", A, Zone::Library),
                card("Swamp", A, Zone::Library),
            ],
        },
    )
    .unwrap();
    let thrill = source(&game, &id("Thrill of Possibility"));
    let own = source(&game, &id("Island"));
    let foreign = source(&game, &id("Lightning Bolt"));
    let cast = |action: &Action| matches!(action,Action::Cast{source,..} if *source==thrill);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let issued = decision
        .offers
        .iter()
        .find(|offer| cast(&offer.action))
        .unwrap();
    let options = &issued
        .choices
        .iter()
        .find(|slot| slot.id == "cost_0")
        .unwrap()
        .options;
    assert_eq!(options, &[ChoiceValue::CostObject { object: own }]);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    for rejected in [thrill, foreign] {
        let bad = command(
            &game,
            A,
            cast,
            vec![choose(
                "cost_0",
                ChoiceValue::CostObject { object: rejected },
            )],
        );
        assert_eq!(
            game.submit(&bad).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
    }
    let chosen = command(
        &game,
        A,
        cast,
        vec![choose("cost_0", ChoiceValue::CostObject { object: own })],
    );
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, chosen);
    assert!(game.snapshot().state().objects_in(A, Zone::Hand).is_empty());
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(game.snapshot().state().objects_in(A, Zone::Hand).len(), 2);
    assert_eq!(
        game.snapshot().state().card(own.id).unwrap().zone,
        Zone::Graveyard
    );
}

#[test]
#[ignore = "requires the reviewed real-card V3 pack in NP_NATIVE_GAME_PACK_V3"]
fn real_undo_mana_reverses_latest_exact_source_and_does_not_survive_pass() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("pinned M2.1 pack path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-1-undo-live".into(),
            seed: 233,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: ["Mountain", "Forest"]
                .into_iter()
                .map(|name| FixtureCard {
                    definition: id(name),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                })
                .collect(),
        },
    )
    .unwrap();
    let mountain = source(&game, &id("Mountain"));
    let forest = source(&game, &id("Forest"));
    let mut journal = Vec::new();
    for source in [mountain, forest] {
        let tap = command(
            &game,
            A,
            |action| matches!(action,Action::Activate{source:found,..} if *found==source),
            Vec::new(),
        );
        apply(&mut game, &mut journal, tap);
    }
    let ready = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offered: Vec<_> = ready
        .offers
        .iter()
        .filter_map(|row| match row.action {
            Action::UndoMana { source } => Some(source),
            _ => None,
        })
        .collect();
    assert_eq!(offered, vec![forest]);
    let latest = command(
        &game,
        A,
        |action| matches!(action,Action::UndoMana{source} if *source==forest),
        Vec::new(),
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut foreign = latest.clone();
    foreign.pilot = B;
    assert_eq!(
        game.submit(&foreign).unwrap_err().code,
        ErrorCode::ForeignPilot
    );
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
    let events = apply(&mut game, &mut journal, latest.clone());
    assert!(events.iter().any(|event| matches!(event,EventKind::ManaUndone {source,bundle:[0,0,0,0,1,0],..} if *source==forest)));
    let after = game.snapshot();
    assert_eq!(after.state().player(A).unwrap().mana, [0, 0, 0, 1, 0, 0]);
    assert!(!after.state().object(forest).unwrap().tapped);
    assert!(after.state().object(mountain).unwrap().tapped);
    assert_eq!(
        game.submit(&latest).unwrap_err().code,
        ErrorCode::StaleRevision
    );
    let earlier = command(
        &game,
        A,
        |action| matches!(action,Action::UndoMana{source} if *source==mountain),
        Vec::new(),
    );
    apply(&mut game, &mut journal, earlier);
    assert_eq!(game.snapshot().state().player(A).unwrap().mana, [0; 6]);

    let tap = command(
        &game,
        A,
        |action| matches!(action,Action::Activate{source,..} if *source==mountain),
        Vec::new(),
    );
    apply(&mut game, &mut journal, tap);
    pass(&mut game, &mut journal, A);
    let snapshot = game.snapshot();
    assert!(
        snapshot
            .state()
            .mana_source_lots(A)
            .unwrap()
            .iter()
            .all(|lot| lot.reversible.is_none())
    );
}

#[test]
#[ignore = "requires the reviewed real-card V3 pack in NP_NATIVE_GAME_PACK_V3"]
fn real_owner_relative_trigger_recovers_rites_and_pays_its_own_creature_cost() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("pinned M2.1 pack path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, seat, zone| FixtureCard {
        definition: id(name),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander: false,
    };
    let mut cards = vec![
        card("Ardent Elementalist", A, Zone::Hand),
        card("Village Rites", A, Zone::Graveyard),
        card("Arcane Signet", A, Zone::Graveyard),
        card("Fling", B, Zone::Graveyard),
        card("Swamp", A, Zone::Battlefield),
        card("Island", A, Zone::Library),
        card("Forest", A, Zone::Library),
    ];
    cards.extend((0..4).map(|_| card("Mountain", A, Zone::Battlefield)));
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-1-own-graveyard-real".into(),
            seed: 136,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap();
    let swamp = source(&game, &id("Swamp"));
    let rites = source(&game, &id("Village Rites"));
    let mut journal = Vec::new();
    let tap = command(
        &game,
        A,
        |action| matches!(action,Action::Activate{source,..} if *source==swamp),
        vec![],
    );
    apply(&mut game, &mut journal, tap);
    let elementalist = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![choose("reserve_b", ChoiceValue::Number { value: 1 })],
    );
    apply(&mut game, &mut journal, elementalist);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    let place = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let targets: Vec<_> = place
        .offers
        .iter()
        .flat_map(|offer| &offer.choices)
        .filter(|slot| slot.id == "target_0")
        .flat_map(|slot| slot.options.clone())
        .collect();
    assert_eq!(
        targets,
        vec![ChoiceValue::Target {
            target: Target::Object { object: rites }
        }]
    );
    let choose_rites = command(
        &game,
        A,
        |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        vec![choose("target_0", targets[0].clone())],
    );
    apply(&mut game, &mut journal, choose_rites);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    let rites = source(&game, &id("Village Rites"));
    let creature = source(&game, &id("Ardent Elementalist"));
    assert_eq!(
        game.snapshot().state().object(rites).unwrap().zone,
        Zone::Hand
    );
    assert_eq!(
        game.snapshot().state().player(A).unwrap().mana,
        [0, 0, 1, 0, 0, 0]
    );
    let cast = command(
        &game,
        A,
        |action| matches!(action,Action::Cast{source,..} if *source==rites),
        vec![choose(
            "cost_0",
            ChoiceValue::CostObject { object: creature },
        )],
    );
    apply(&mut game, &mut journal, cast);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(game.snapshot().state().objects_in(A, Zone::Hand).len(), 2);
    assert_eq!(
        game.snapshot().state().card(creature.id).unwrap().zone,
        Zone::Graveyard
    );
}

#[test]
#[ignore = "requires the reviewed real-card V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_printed_x_issues_an_exact_bound_and_seals_the_value_through_restore() {
    use _np_rules_native::game::wire::PaymentQuoteRequest;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, zone| FixtureCard {
        definition: definition(name),
        owner: A,
        controller: A,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-declared-x".into(),
            seed: 41,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Secure the Wastes", Zone::Hand),
                card("Plains", Zone::Battlefield),
                card("Forest", Zone::Battlefield),
                card("Forest", Zone::Battlefield),
            ],
        },
    )
    .unwrap();
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let wanted = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision
        .offers
        .iter()
        .find(|row| wanted(&row.action))
        .unwrap();
    let x = offer.choices.iter().find(|slot| slot.id == "x").unwrap();
    assert!(matches!(
        x.options.as_slice(),
        [ChoiceValue::NumberRange {
            minimum: 0,
            maximum: 2,
            ..
        }]
    ));
    let partial = game
        .quote_payment(
            Viewer::Seat(A),
            &PaymentQuoteRequest {
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: offer.id,
                prefix: Selection::default(),
            },
        )
        .unwrap();
    assert!(!partial.can_finish);
    assert!(partial.next.iter().any(|slot| slot.id == "x"));

    let bad = command(
        &game,
        A,
        wanted,
        vec![choose("x", ChoiceValue::Number { value: 3 })],
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&bad).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());

    let unsupported_y = command(
        &game,
        A,
        wanted,
        vec![
            choose("x", ChoiceValue::Number { value: 2 }),
            choose("y", ChoiceValue::Number { value: 1 }),
        ],
    );
    let y_refusal=game.submit(&unsupported_y).unwrap_err().code;
    assert_eq!(y_refusal,ErrorCode::InvalidSelection);
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());
    let after_y_refusal=game.snapshot();

    let mut zero = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    let mut zero_journal = Vec::new();
    let zero_command = command(
        &zero,
        A,
        wanted,
        vec![choose("x", ChoiceValue::Number { value: 0 })],
    );
    apply(&mut zero, &mut zero_journal, zero_command);
    assert_eq!(
        stack(zero.snapshot().state())[0]
            .paid_cost
            .as_ref()
            .unwrap()
            .mana_spent,
        [1, 0, 0, 0, 0, 0]
    );
    pass(&mut zero, &mut zero_journal, A);
    pass(&mut zero, &mut zero_journal, B);
    assert!(
        !zero
            .snapshot()
            .state()
            .battlefield()
            .any(|card| card.physical.is_none())
    );

    let chosen = command(
        &game,
        A,
        wanted,
        vec![choose("x", ChoiceValue::Number { value: 2 })],
    );
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, chosen);
    let held = game.snapshot();
    let receipt = stack(held.state())[0].paid_cost.as_ref().unwrap();
    assert_eq!(receipt.declaration.announced_x, Some(2));
    assert_eq!(receipt.declaration.announced_y, None);
    assert_eq!(receipt.mana_spent, [1, 0, 0, 0, 2, 0]);
    let item = &stack(held.state())[0];
    assert_eq!(
        _np_rules_native::game::actions::spell_mana_spent(item),
        Some((item.object.source.unwrap(), [1, 0, 0, 0, 2, 0]))
    );
    assert_eq!(
        receipt.mana_colors_spent().collect::<Vec<_>>(),
        [
            _np_rules_native::game::artifacts::ManaColor::White,
            _np_rules_native::game::artifacts::ManaColor::Green,
        ]
    );

    // Stock accepts a retained Y only next to X. It does not offer a fresh Y cast.
    let mut retained_wire = serde_json::to_value(&held).unwrap();
    let declaration =
        &mut retained_wire["state"]["scheduler"]["stack"][0]["paid_cost"]["declaration"];
    assert!(declaration.get("announced_y").is_none());
    declaration["announced_y"] = serde_json::json!(7);
    let mut retained = Game::restore(
        catalog.clone(),
        serde_json::from_value(retained_wire).unwrap(),
    )
    .unwrap();
    let restored = retained.snapshot();
    let exact_held=serde_json::to_value(&held).unwrap();
    let stored = &stack(restored.state())[0]
        .paid_cost
        .as_ref()
        .unwrap()
        .declaration;
    assert_eq!((stored.announced_x, stored.announced_y), (Some(2), Some(7)));

    let mut replay = Game::restore(catalog, held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    for command in &journal[1..] {
        replay.submit(command).unwrap();
        retained.submit(command).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&replay.snapshot()).unwrap()
    );
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&retained.snapshot()).unwrap()
    );
    let final_state = game.snapshot();
    capture_actions_field_case("actions-x-y-stack-payment.json", &serde_json::json!({
        "before": serde_json::from_slice::<serde_json::Value>(&before).unwrap(),
        "refused": {"code": y_refusal,"snapshot": after_y_refusal},
        "held": exact_held,
        "retained_y_restored": restored,
        "terminal": final_state,
        "retained_y_terminal": retained.snapshot(),
    }));
    let tokens = final_state
        .state()
        .battlefield()
        .filter(|card| card.controller == A && card.physical.is_none())
        .count();
    assert_eq!(tokens, 2);
}

#[test]
#[ignore = "requires the reviewed real-card V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_kicker_is_paid_only_when_selected_before_the_stack_and_no_land_is_a_target() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, seat, zone| FixtureCard {
        definition: definition(name),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-kicker".into(),
            seed: 37,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Into the Roil", A, Zone::Hand),
                card("Plains", A, Zone::Library),
                card("Island", A, Zone::Battlefield),
                card("Island", A, Zone::Battlefield),
                card("Forest", A, Zone::Battlefield),
                card("Forest", A, Zone::Battlefield),
                card("Mountain", B, Zone::Battlefield),
                card("Sol Ring", B, Zone::Battlefield),
            ],
        },
    )
    .unwrap();
    let land = source(&game, &definition("Mountain"));
    let artifact = source(&game, &definition("Sol Ring"));
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let selection = |object| {
        vec![
            choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Object { object },
                },
            ),
            choose("kicker", ChoiceValue::Option { id: "pay".into() }),
        ]
    };
    let bad = command(&game, A, cast, selection(land));
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&bad).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());
    let mut base = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    let mut base_journal = Vec::new();
    let base_command = command(
        &base,
        A,
        cast,
        vec![choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Object { object: artifact },
            },
        )],
    );
    apply(&mut base, &mut base_journal, base_command);
    assert!(
        !stack(base.snapshot().state())[0]
            .paid_cost
            .as_ref()
            .unwrap()
            .declaration
            .kicker_paid
    );
    pass(&mut base, &mut base_journal, A);
    pass(&mut base, &mut base_journal, B);
    assert!(base.snapshot().state().objects_in(A, Zone::Hand).is_empty());

    let kicked = command(&game, A, cast, selection(artifact));
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, kicked);
    let held = game.snapshot();
    let receipt = stack(held.state())[0].paid_cost.as_ref().unwrap();
    assert!(receipt.declaration.kicker_paid);
    assert_eq!(receipt.mana_spent, [0, 2, 0, 0, 2, 0]);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    let final_state = game.snapshot();
    assert_eq!(
        final_state.state().card(artifact.id).unwrap().zone,
        Zone::Hand
    );
    assert_eq!(final_state.state().objects_in(A, Zone::Hand).len(), 1);
}

#[test]
#[ignore = "requires the reviewed restricted-mana V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_creature_only_mana_cannot_seed_signet_before_a_creature_cast() {
    use _np_rules_native::game::artifacts::{ManaColor, ManaSpendRestriction};
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, zone| FixtureCard {
        definition: definition(name),
        owner: A,
        controller: A,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-restricted".into(),
            seed: 94,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Ancient Ziggurat", Zone::Battlefield),
                card("Simic Signet", Zone::Battlefield),
                card("Llanowar Elves", Zone::Hand),
            ],
        },
    )
    .unwrap();
    let land = source(&game, &definition("Ancient Ziggurat"));
    let signet = source(&game, &definition("Simic Signet"));
    let elf = source(&game, &definition("Llanowar Elves"));
    let tap = command(
        &game,
        A,
        |action| matches!(action,Action::Activate{source,..} if *source==land),
        vec![choose(
            "mana_output",
            ChoiceValue::ManaOutput {
                mode: ManaModeId::Color(ManaColor::Green),
            },
        )],
    );
    let mut journal = Vec::new();
    let events = apply(&mut game, &mut journal, tap);
    assert!(
        events
            .iter()
            .any(|event| matches!(event,EventKind::ManaProduced {
        source,bundle:[0,0,0,0,1,0],restriction:Some(ManaSpendRestriction::CreatureSpellOnly),..
    } if *source==land))
    );
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    assert!(
        !decision
            .offers
            .iter()
            .any(|offer| matches!(offer.action,Action::Activate{source,..} if source==signet))
    );
    let cast = |action: &Action| matches!(action,Action::Cast{source,..} if *source==elf);
    let wrong = command(
        &game,
        A,
        cast,
        vec![
            choose(
                "payment",
                ChoiceValue::Option {
                    id: "manual".into(),
                },
            ),
            choose("restrict_g", ChoiceValue::Number { value: 0 }),
        ],
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&wrong).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());
    let approved = command(
        &game,
        A,
        cast,
        vec![
            choose(
                "payment",
                ChoiceValue::Option {
                    id: "manual".into(),
                },
            ),
            choose("restrict_g", ChoiceValue::Number { value: 1 }),
        ],
    );
    apply(&mut game, &mut journal, approved);
    assert_eq!(game.snapshot().state().player(A).unwrap().mana, [0; 6]);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(
        game.snapshot().state().card(elf.id).unwrap().zone,
        Zone::Battlefield
    );
}

#[test]
#[ignore = "requires the reviewed real-card V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_unearth_limits_printed_graveyard_value_and_cycles_through_a_paid_hand_departure() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-unearth-cycling".into(),
            seed: 27,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Unearth", A, Zone::Hand),
                card("Mountain", A, Zone::Library),
                card("Swamp", A, Zone::Battlefield),
                card("Swamp", A, Zone::Battlefield),
                card("Llanowar Elves", A, Zone::Graveyard),
                card("Ghalta, Primal Hunger", A, Zone::Graveyard),
                card("Grizzly Bears", B, Zone::Graveyard),
            ],
        },
    )
    .unwrap();
    let spell = source(&game, &definition("Unearth"));
    let elf = source(&game, &definition("Llanowar Elves"));
    let costly = source(&game, &definition("Ghalta, Primal Hunger"));
    let foreign = source(&game, &definition("Grizzly Bears"));
    let cast = |action: &Action| matches!(action,Action::Cast{source,..} if *source==spell);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let options = &decision
        .offers
        .iter()
        .find(|row| cast(&row.action))
        .unwrap()
        .choices
        .iter()
        .find(|slot| slot.id == "target_0")
        .unwrap()
        .options;
    assert_eq!(
        options,
        &[ChoiceValue::Target {
            target: Target::Object { object: elf }
        }]
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    for object in [costly, foreign] {
        let bad = command(
            &game,
            A,
            cast,
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Object { object },
                },
            )],
        );
        assert_eq!(
            game.submit(&bad).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());
    }
    let mut cast_game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    let ordinary = command(
        &cast_game,
        A,
        cast,
        vec![choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Object { object: elf },
            },
        )],
    );
    let mut cast_log = Vec::new();
    apply(&mut cast_game, &mut cast_log, ordinary);
    pass(&mut cast_game, &mut cast_log, A);
    pass(&mut cast_game, &mut cast_log, B);
    assert_eq!(
        cast_game.snapshot().state().card(elf.id).unwrap().zone,
        Zone::Battlefield
    );

    let cycle = command(
        &game,
        A,
        |action| matches!(action,Action::Activate{source,..} if *source==spell),
        vec![],
    );
    let mut journal = Vec::new();
    let emitted = apply(&mut game, &mut journal, cycle);
    assert!(
        emitted
            .iter()
            .any(|event| matches!(event,EventKind::Cycled{seat:A,source,..} if *source==spell))
    );
    let held = game.snapshot();
    let entry = &stack(held.state())[0];
    assert_eq!(
        entry
            .paid_cost
            .as_ref()
            .unwrap()
            .source_payment
            .unwrap()
            .object,
        spell
    );
    assert_eq!(held.state().card(spell.id).unwrap().zone, Zone::Graveyard);
    let mut missing_discard = serde_json::to_value(&held).unwrap();
    missing_discard["state"]["scheduler"]["stack"][0]["paid_cost"]
        .as_object_mut()
        .unwrap()
        .remove("source_payment")
        .unwrap();
    assert_eq!(
        Game::restore(
            catalog.clone(),
            serde_json::from_value(missing_discard).unwrap(),
        )
        .err()
        .unwrap()
        .code,
        ErrorCode::InvalidState
    );
    let mut restored = Game::restore(catalog, held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    for action in &journal[1..] {
        restored.submit(action).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
    assert_eq!(game.snapshot().state().objects_in(A, Zone::Hand).len(), 1);
}

#[test]
#[ignore = "requires the reviewed grouped-target V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_bite_down_preserves_two_target_roles_and_cannot_use_a_replaced_source() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-bite-roles".into(),
            seed: 28,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Bite Down", A, Zone::Hand),
                card("Forest", A, Zone::Battlefield),
                card("Forest", A, Zone::Battlefield),
                card("Llanowar Elves", A, Zone::Battlefield),
                card("Grizzly Bears", B, Zone::Battlefield),
                card("Island", B, Zone::Battlefield),
                card("Unsummon", B, Zone::Hand),
            ],
        },
    )
    .unwrap();
    let elf = source(&game, &definition("Llanowar Elves"));
    let bear = source(&game, &definition("Grizzly Bears"));
    let choose_target = |slot, object| {
        choose(
            slot,
            ChoiceValue::Target {
                target: Target::Object { object },
            },
        )
    };
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let bad = command(
        &game,
        A,
        cast,
        vec![
            choose_target("target_0", bear),
            choose_target("target_1", elf),
        ],
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&bad).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());

    let chosen = command(
        &game,
        A,
        cast,
        vec![
            choose_target("target_0", elf),
            choose_target("target_1", bear),
        ],
    );
    let mut control = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    let mut control_log = Vec::new();
    apply(&mut control, &mut control_log, chosen.clone());
    pass(&mut control, &mut control_log, A);
    pass(&mut control, &mut control_log, B);
    assert_eq!(
        control
            .snapshot()
            .state()
            .object(bear)
            .unwrap()
            .marked_damage,
        1
    );

    let mut journal = Vec::new();
    apply(&mut game, &mut journal, chosen);
    pass(&mut game, &mut journal, A);
    let response = command(&game, B, cast, vec![choose_target("target_0", elf)]);
    apply(&mut game, &mut journal, response);
    pass(&mut game, &mut journal, B);
    pass(&mut game, &mut journal, A);
    assert!(game.snapshot().state().object(elf).is_err());
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(
        game.snapshot().state().object(bear).unwrap().marked_damage,
        0
    );
}
#[test]
#[ignore = "requires the reviewed real-card V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_v4_total_cost_freezes_power_sum_and_all_creature_count() {
    use _np_rules_native::game::wire::PaymentQuoteRequest;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    for spell in ["Ghalta, Primal Hunger", "Blasphemous Act"] {
        let ghalta = spell == "Ghalta, Primal Hunger";
        let land = if ghalta { "Forest" } else { "Mountain" };
        let mut cards = vec![
            card(spell, A, Zone::Hand),
            card("Grizzly Bears", A, Zone::Battlefield),
            card("Wind Drake", A, Zone::Battlefield),
            card("Canopy Baloth", B, Zone::Battlefield),
            card("Ornithopter", B, Zone::Battlefield),
            card("Sol Ring", A, Zone::Battlefield),
            card("Mind Stone", A, Zone::Battlefield),
            card(land, A, Zone::Battlefield),
            card(land, A, Zone::Battlefield),
        ];
        if ghalta {
            cards.extend([
                card(land, A, Zone::Battlefield),
                card("Giant Growth", A, Zone::Hand),
            ]);
        }
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: format!("m2-2-real-price-{spell}"),
                seed: 112,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B]
                    .into_iter()
                    .map(|seat| FixturePlayer {
                        label: format!("Pilot {}", seat.0),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        let spell_ref = source(&game, &definition(spell));
        let bears = source(&game, &definition("Grizzly Bears"));
        let cast_spell =
            |action: &Action| matches!(action, Action::Cast { source, .. } if *source == spell_ref);
        let initial = game.snapshot();
        let land_id = definition(land);
        let lands: Vec<_> = initial
            .state()
            .battlefield()
            .filter(|card| card.controller == A && card.definition == land_id)
            .map(|card| card.reference())
            .collect();
        let mut journal = Vec::new();
        let tap = |game: &mut Game, journal: &mut Vec<Command>, object| {
            let next = command(
                game,
                A,
                |action| matches!(action, Action::Activate { source, .. } if *source == object),
                Vec::new(),
            );
            apply(game, journal, next);
        };
        let mut unused_lands = lands.into_iter();
        if ghalta {
            let open = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            assert!(!open.offers.iter().any(|offer| cast_spell(&offer.action)));
            tap(&mut game, &mut journal, unused_lands.next().unwrap());
            let growth = source(&game, &definition("Giant Growth"));
            let pump = command(
                &game,
                A,
                |action| matches!(action, Action::Cast { source, .. } if *source == growth),
                vec![choose(
                    "target_0",
                    ChoiceValue::Target {
                        target: Target::Object { object: bears },
                    },
                )],
            );
            apply(&mut game, &mut journal, pump);
            pass(&mut game, &mut journal, A);
            pass(&mut game, &mut journal, B);
        }
        for land in unused_lands {
            tap(&mut game, &mut journal, land);
        }
        for name in ["Sol Ring", "Mind Stone"] {
            let mana_source = source(&game, &definition(name));
            tap(&mut game, &mut journal, mana_source);
        }
        let cast = command(&game, A, cast_spell, Vec::new());
        let request = PaymentQuoteRequest {
            expected_revision: cast.expected_revision,
            decision_id: cast.decision_id,
            offer_id: cast.offer_id,
            prefix: Selection::default(),
        };
        let price = game
            .quote_payment(Viewer::Seat(A), &request)
            .unwrap()
            .price
            .unwrap();
        let (generic, fixed, spent) = if ghalta {
            (3, [0, 0, 0, 0, 2, 0], [0, 0, 0, 0, 2, 3])
        } else {
            (4, [0, 0, 0, 1, 0, 0], [0, 0, 0, 2, 0, 3])
        };
        assert_eq!((price.generic, price.colored), (generic, fixed));
        assert_eq!(
            game.quote_payment(Viewer::Seat(B), &request)
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
        apply(&mut game, &mut journal, cast);
        let held = game.snapshot();
        let receipt = stack(held.state())[0].paid_cost.as_ref().unwrap();
        assert_eq!(receipt.mana_spent, spent);
        assert_eq!(held.state().player(A).unwrap().mana, [0; 6]);
        let mut replay = Game::restore(catalog.clone(), held).unwrap();
        let before = journal.len();
        pass(&mut game, &mut journal, A);
        pass(&mut game, &mut journal, B);
        for command in &journal[before..] {
            replay.submit(command).unwrap();
        }
        let resolved = game.snapshot();
        assert_eq!(
            serde_json::to_vec(&resolved).unwrap(),
            serde_json::to_vec(&replay.snapshot()).unwrap()
        );
        let state = resolved.state();
        if ghalta {
            assert_eq!(state.card(spell_ref.id).unwrap().zone, Zone::Battlefield);
        } else {
            assert_eq!(state.card(spell_ref.id).unwrap().zone, Zone::Graveyard);
            assert_eq!(state.card(bears.id).unwrap().zone, Zone::Graveyard);
            assert_eq!(state.objects_in(B, Zone::Graveyard).len(), 2);
        }
    }
}

#[test]
#[ignore = "requires the reviewed Return to Nature V4 diagnostic pack"]
fn real_modal_return_to_nature_keeps_branch_targets_and_receipt_exact() {
    use _np_rules_native::game::artifacts::cost::ModeId;
    use _np_rules_native::game::wire::PaymentQuoteRequest;

    let path =
        std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("reviewed V4 modal diagnostic pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-v4-modal-return-to-nature".into(),
            seed: 64,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Return to Nature", A, Zone::Hand),
                card("Forest", A, Zone::Battlefield),
                card("Forest", A, Zone::Battlefield),
                card("Sol Ring", B, Zone::Battlefield),
                card("Grizzly Bears", B, Zone::Graveyard),
            ],
        },
    )
    .unwrap();

    let artifact = source(&game, &definition("Sol Ring"));
    let graveyard = source(&game, &definition("Grizzly Bears"));
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| cast(&offer.action))
        .unwrap();
    let modes = &offer
        .choices
        .iter()
        .find(|slot| slot.id == "mode")
        .unwrap()
        .options;
    assert_eq!(
        modes,
        &[
            ChoiceValue::Option {
                id: "mode_0".into()
            },
            ChoiceValue::Option {
                id: "mode_2".into()
            },
        ],
    );

    let choose_exile = || {
        choose(
            "mode",
            ChoiceValue::Option {
                id: "mode_2".into(),
            },
        )
    };
    let target_object = |slot, object| {
        choose(
            slot,
            ChoiceValue::Target {
                target: Target::Object { object },
            },
        )
    };
    let quote = game
        .quote_payment(
            Viewer::Seat(A),
            &PaymentQuoteRequest {
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: offer.id,
                prefix: Selection {
                    choices: vec![choose_exile()],
                },
            },
        )
        .unwrap();
    assert!(!quote.can_finish);
    let target = quote
        .next
        .iter()
        .find(|slot| slot.id == "mode_2_target_0")
        .unwrap();
    assert_eq!(
        target.options,
        vec![ChoiceValue::Target {
            target: Target::Object { object: graveyard }
        }]
    );
    assert!(!quote.next.iter().any(|slot| slot.id == "mode_0_target_0"));

    let cross_mode = command(
        &game,
        A,
        cast,
        vec![choose_exile(), target_object("mode_0_target_0", artifact)],
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&cross_mode).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
    let actual = command(
        &game,
        A,
        cast,
        vec![choose_exile(), target_object("mode_2_target_0", graveyard)],
    );
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, actual);
    let held = game.snapshot();
    let entry = &stack(held.state())[0];
    assert_eq!(
        entry.paid_cost.as_ref().unwrap().declaration.mode,
        Some(ModeId(2))
    );
    assert_eq!(
        entry.object.targets,
        vec![Target::Object { object: graveyard }]
    );
    let mut replay = Game::restore(catalog, held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    for command in &journal[1..] {
        replay.submit(command).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&replay.snapshot()).unwrap()
    );
    assert_eq!(
        game.snapshot().state().card(graveyard.id).unwrap().zone,
        Zone::Exile
    );
    assert_eq!(
        game.snapshot().state().object(artifact).unwrap().zone,
        Zone::Battlefield
    );
}

#[test]
#[ignore = "requires the reviewed M2.3 shared native playthrough pack"]
fn real_fixed_flashback_exiles_only_the_actual_countered_graveyard_cast() {
    use _np_rules_native::game::artifacts::cast_permissions::CastMethod;
    use _np_rules_native::game::wire::PaymentQuoteRequest;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed M2.3 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let fixture_card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    for (origin, chosen_method, expected_generic, terminal) in [
        (Zone::Graveyard, CastMethod::Flashback, 4, Zone::Exile),
        (Zone::Hand, CastMethod::Printed, 0, Zone::Graveyard),
    ] {
        let mut cards = vec![
            fixture_card("Firebolt", A, origin),
            fixture_card("Counterspell", B, Zone::Hand),
        ];
        cards.extend((0..5).map(|_| fixture_card("Mountain", A, Zone::Battlefield)));
        cards.extend((0..2).map(|_| fixture_card("Island", B, Zone::Battlefield)));
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: format!("m2-3-firebolt-from-{origin:?}"),
                seed: 34,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B]
                    .into_iter()
                    .map(|seat| FixturePlayer {
                        label: format!("Pilot {}", seat.0),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();

        let original = source(&game, &definition("Firebolt"));
        let counterspell = source(&game, &definition("Counterspell"));
        let cast =
            |action: &Action| matches!(action, Action::Cast { source, .. } if *source == original);
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| cast(&offer.action))
            .unwrap();
        let target = choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Player { seat: B },
            },
        );
        let quote = game
            .quote_payment(
                Viewer::Seat(A),
                &PaymentQuoteRequest {
                    expected_revision: decision.revision,
                    decision_id: decision.id,
                    offer_id: offer.id,
                    prefix: Selection {
                        choices: vec![target.clone()],
                    },
                },
            )
            .unwrap();
        assert!(quote.can_finish);
        let price = quote.price.unwrap();
        assert_eq!(price.generic, expected_generic);
        assert_eq!(price.colored, [0, 0, 0, 1, 0, 0]);
        let mut journal = Vec::new();
        let announce = command(&game, A, cast, vec![target]);
        let emitted = apply(&mut game, &mut journal, announce);
        assert!(
            emitted
                .iter()
                .any(|event| matches!(event, EventKind::SpellCast {
                    seat: A, origin: from, .. } if *from == origin
                ))
        );
        let held = game.snapshot();
        let entry = &stack(held.state())[0];
        assert_eq!(
            entry.paid_cost.as_ref().unwrap().declaration.cast_method,
            chosen_method
        );
        let firebolt = entry.id;
        let mut recovered = Game::restore(catalog.clone(), held).unwrap();

        pass(&mut game, &mut journal, A);
        let before_stale = serde_json::to_vec(&game.snapshot()).unwrap();
        let unknown = _np_rules_native::game::state::StackId(firebolt.0 + 7);
        let forged = command(
            &game,
            B,
            |action| matches!(action, Action::Cast { source, .. } if *source == counterspell),
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Stack { stack: unknown },
                },
            )],
        );
        assert_eq!(
            game.submit(&forged).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before_stale);
        let counter = command(
            &game,
            B,
            |action| matches!(action, Action::Cast { source, .. } if *source == counterspell),
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Stack { stack: firebolt },
                },
            )],
        );
        apply(&mut game, &mut journal, counter);
        pass(&mut game, &mut journal, B);
        pass(&mut game, &mut journal, A);
        assert_eq!(
            game.snapshot().state().card(original.id).unwrap().zone,
            terminal
        );
        assert!(
            !stack(game.snapshot().state())
                .iter()
                .any(|item| item.id == firebolt)
        );
        assert_eq!(game.snapshot().state().player(B).unwrap().life, 40);
        for command in &journal[1..] {
            recovered.submit(command).unwrap();
        }
        assert_eq!(
            serde_json::to_vec(&game.snapshot()).unwrap(),
            serde_json::to_vec(&recovered.snapshot()).unwrap()
        );
    }
}

#[test]
#[ignore = "requires the reviewed M2.3 shared native playthrough pack"]
fn real_printed_flash_issues_off_turn_under_a_live_spell() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed M2.3 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-3-printed-flash".into(),
            seed: 34,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Lightning Bolt", A, Zone::Hand),
                card("Mountain", A, Zone::Battlefield),
                card("Spectral Sailor", B, Zone::Hand),
                card("Grizzly Bears", B, Zone::Hand),
                card("Forest", B, Zone::Battlefield),
                card("Island", B, Zone::Battlefield),
            ],
        },
    )
    .unwrap();

    let bolt_source = source(&game, &definition("Lightning Bolt"));
    let sailor = source(&game, &definition("Spectral Sailor"));
    let grizzly = source(&game, &definition("Grizzly Bears"));
    let bolt = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == bolt_source),
        vec![choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Player { seat: B },
            },
        )],
    );
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, bolt);
    pass(&mut game, &mut journal, A);
    let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
    assert!(
        !decision
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == grizzly))
    );
    let cast = command(
        &game,
        B,
        |action| matches!(action, Action::Cast { source, .. } if *source == sailor),
        vec![],
    );
    apply(&mut game, &mut journal, cast);
    assert_eq!(stack(game.snapshot().state()).len(), 2);
    pass(&mut game, &mut journal, B);
    pass(&mut game, &mut journal, A);
    assert_eq!(
        game.snapshot().state().card(sailor.id).unwrap().zone,
        Zone::Battlefield
    );
    assert_eq!(stack(game.snapshot().state()).len(), 1);
}

#[test]
#[ignore = "requires the reviewed shared V5 native playthrough pack"]
fn real_siege_gang_can_sacrifice_its_exact_own_source_for_activated_damage() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed V5 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let fixture_card = |name, owner| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone: Zone::Battlefield,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-3-real-siege-gang-self-payment".into(),
            seed: 123,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                fixture_card("Siege-Gang Commander", A),
                fixture_card("Goblin Shortcutter", B),
                fixture_card("Mountain", A),
                fixture_card("Mountain", A),
            ],
        },
    )
    .unwrap();

    let siege_gang = source(&game, &definition("Siege-Gang Commander"));
    let opposing_goblin = source(&game, &definition("Goblin Shortcutter"));
    let activation = |action: &Action| matches!(action, Action::Activate { source, .. } if *source == siege_gang);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| activation(&offer.action))
        .unwrap();
    let object_slot = offer
        .choices
        .iter()
        .find(|slot| slot.id == "cost_0")
        .unwrap();
    assert_eq!(
        object_slot.options,
        [ChoiceValue::CostObject { object: siege_gang }]
    );
    let build = |paid_object| {
        vec![
            choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Player { seat: B },
                },
            ),
            choose(
                "cost_0",
                ChoiceValue::CostObject {
                    object: paid_object,
                },
            ),
        ]
    };
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    let foreign_cost = command(&game, A, activation, build(opposing_goblin));
    assert_eq!(
        game.submit(&foreign_cost).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());

    let mut journal = Vec::new();
    let legal = command(&game, A, activation, build(siege_gang));
    apply(&mut game, &mut journal, legal);
    let held = game.snapshot();
    assert_eq!(
        held.state().card(siege_gang.id).unwrap().zone,
        Zone::Graveyard
    );
    let paid = stack(held.state())[0].paid_cost.as_ref().unwrap();
    assert!(paid.source_payment.is_none());
    assert_eq!(paid.departure_for_source().unwrap().object, siege_gang);
    assert_eq!(
        paid.source_damage.as_ref().unwrap().object,
        Some(siege_gang)
    );

    let mut resumed = Game::restore(catalog, held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 38);
    for command in &journal[1..] {
        resumed.submit(command).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&resumed.snapshot()).unwrap()
    );
}

#[test]
#[ignore = "requires the actual Powder Crew V5 pack in the shared gate"]
fn real_bushwhacker_uses_only_its_exact_paid_permanent_cast_for_kicked_entry() {
    use _np_rules_native::game::artifacts::Keyword;
    use _np_rules_native::game::layers::effective_creature;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed shared V5 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let fixture_card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    for (origin, kicked) in [
        (Zone::Hand, true),
        (Zone::Hand, false),
        (Zone::Graveyard, false),
    ] {
        let mut cards = vec![
            fixture_card("Goblin Bushwhacker", A, origin),
            fixture_card("Grizzly Bears", A, Zone::Battlefield),
            fixture_card("Llanowar Elves", B, Zone::Battlefield),
            fixture_card("Mountain", A, Zone::Battlefield),
            fixture_card("Mountain", A, Zone::Battlefield),
        ];
        if origin == Zone::Graveyard {
            cards.push(fixture_card("Unearth", A, Zone::Hand));
            cards.push(fixture_card("Swamp", A, Zone::Battlefield));
        }
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: format!("m2-3-native-bushwhacker-{origin:?}-{kicked}"),
                seed: 123,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B]
                    .into_iter()
                    .map(|seat| FixturePlayer {
                        label: format!("Pilot {}", seat.0),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        let original = source(&game, &definition("Goblin Bushwhacker"));
        let friend = source(&game, &definition("Grizzly Bears"));
        let opponent = source(&game, &definition("Llanowar Elves"));
        let spell = if origin == Zone::Graveyard {
            source(&game, &definition("Unearth"))
        } else {
            original
        };
        let selection = if origin == Zone::Graveyard {
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Object { object: original },
                },
            )]
        } else if kicked {
            vec![choose("kicker", ChoiceValue::Option { id: "pay".into() })]
        } else {
            vec![]
        };
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            selection,
        );
        let mut journal = Vec::new();
        let event_list = apply(&mut game, &mut journal, cast);
        assert!(
            event_list
                .iter()
                .any(|event| matches!(event, EventKind::SpellCast {
            kicker_paid, .. } if *kicker_paid == kicked))
        );
        let announced = game.snapshot();
        let mut restored = Game::restore(catalog.clone(), announced).unwrap();
        pass(&mut game, &mut journal, A);
        pass(&mut game, &mut journal, B);
        let entry = game.snapshot();
        let bushwhacker = entry.state().card(original.id).unwrap();
        assert_eq!(bushwhacker.zone, Zone::Battlefield);
        assert_eq!(stack(entry.state()).len(), usize::from(kicked));
        let bushwhacker = bushwhacker.reference();
        if kicked {
            pass(&mut game, &mut journal, A);
            pass(&mut game, &mut journal, B);
        }
        let finish = game.snapshot();
        let check = |object, expected_power, haste| {
            let creature = effective_creature(finish.state(), &catalog, object)
                .unwrap()
                .unwrap();
            assert_eq!(creature.power, expected_power);
            assert_eq!(creature.has_keyword(Keyword::Haste), haste);
        };
        check(friend, if kicked { 3 } else { 2 }, kicked);
        check(bushwhacker, if kicked { 2 } else { 1 }, kicked);
        check(opponent, 1, false);
        for command in &journal[1..] {
            restored.submit(command).unwrap();
        }
        assert_eq!(
            serde_json::to_vec(&finish).unwrap(),
            serde_json::to_vec(&restored.snapshot()).unwrap(),
        );
    }
}

#[test]
#[ignore = "requires the reviewed shared V5 native playthrough pack"]
fn real_wrenn_exile_permission_can_play_a_land_and_restore_a_paid_stack_spell() {
    use _np_rules_native::game::actions::{OfferedCastRoute, offered_cast_route};

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed V5 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, zone| FixtureCard {
        definition: definition(name),
        owner: A,
        controller: A,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-3-real-wrenn-permits-two-actual-arrivals".into(),
            seed: 89,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Wrenn's Resolve", Zone::Hand),
                card("Mountain", Zone::Battlefield),
                card("Mountain", Zone::Battlefield),
                card("Mountain", Zone::Battlefield),
                card("Forest", Zone::Library),
                card("Grizzly Bears", Zone::Library),
            ],
        },
    )
    .unwrap();

    let impulse = source(&game, &definition("Wrenn's Resolve"));
    let forest = source(&game, &definition("Forest"));
    let bears = source(&game, &definition("Grizzly Bears"));
    let start = command(
        &game,
        A,
        |action| matches!(action,Action::Cast{source,..} if *source==impulse),
        vec![],
    );
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, start);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);

    let public = game.snapshot();
    let exiled_forest = public.state().card(forest.id).unwrap();
    let exiled_bears = public.state().card(bears.id).unwrap();
    assert_eq!(
        (exiled_forest.zone, exiled_bears.zone),
        (Zone::Exile, Zone::Exile)
    );
    let exiled_forest = exiled_forest.reference();
    let exiled_bears = exiled_bears.reference();
    let land_start = command(
        &game,
        A,
        |action| matches!(action,Action::PlayLand{source} if *source==exiled_forest),
        vec![],
    );
    apply(&mut game, &mut journal, land_start);
    let after_land = game.snapshot();
    assert_eq!(
        after_land.state().card(forest.id).unwrap().zone,
        Zone::Battlefield
    );
    assert_eq!(
        after_land.state().player(A).unwrap().land_plays_remaining,
        0
    );
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| offered_cast_route(offer) == Some(OfferedCastRoute::GrantedPrinted))
        .unwrap();
    assert!(matches!(&offer.action, Action::Cast{source,..} if *source==exiled_bears));
    let action = offer.action.clone();
    let cast = command(&game, A, |current| *current == action, vec![]);
    let event_list = apply(&mut game, &mut journal, cast);
    assert!(event_list.iter().any(|event| matches!(
        event,
        EventKind::SpellCast {
            origin: Zone::Exile,
            ..
        }
    )));
    let held = game.snapshot();
    let entry = &stack(held.state())[0];
    assert!(
        entry
            .paid_cost
            .as_ref()
            .unwrap()
            .declaration
            .play_permission
            .is_some()
    );
    let mut restored = Game::restore(catalog, held).unwrap();
    let continued = journal.len();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    for command in &journal[continued..] {
        restored.submit(command).unwrap();
    }
    let finish = game.snapshot();
    assert_eq!(
        finish.state().card(bears.id).unwrap().zone,
        Zone::Battlefield
    );
    assert_eq!(
        serde_json::to_vec(&finish).unwrap(),
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
}

#[test]
#[ignore = "requires the reviewed shared V5 native playthrough pack"]
fn real_mizzium_mortars_overload_has_actual_alternate_price_and_no_target_slots() {
    use _np_rules_native::game::actions::{OfferedCastRoute, offered_cast_route};
    use _np_rules_native::game::artifacts::cast_permissions::CastMethod;
    use _np_rules_native::game::wire::PaymentQuoteRequest;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed V5 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut cards = vec![
        card("Mizzium Mortars", A, Zone::Hand),
        card("Rumbling Baloth", A, Zone::Battlefield),
        card("Grizzly Bears", B, Zone::Battlefield),
        card("Llanowar Elves", B, Zone::Battlefield),
    ];
    cards.extend((0..6).map(|_| card("Mountain", A, Zone::Battlefield)));
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-3-real-mortars-overloads-both-opposing-creatures".into(),
            seed: 89,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap();
    let own = source(&game, &definition("Rumbling Baloth"));
    let first = source(&game, &definition("Grizzly Bears"));
    let second = source(&game, &definition("Llanowar Elves"));
    let physical = source(&game, &definition("Mizzium Mortars"));

    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let normal = decision
        .offers
        .iter()
        .find(|offer| offered_cast_route(offer) == Some(OfferedCastRoute::Printed))
        .unwrap();
    let alternate = decision
        .offers
        .iter()
        .find(|offer| offered_cast_route(offer) == Some(OfferedCastRoute::Overload))
        .unwrap();
    assert!(normal.choices.iter().any(|slot| slot.id == "target_0"));
    assert!(
        !alternate
            .choices
            .iter()
            .any(|slot| slot.id.starts_with("target_"))
    );
    let quote = game
        .quote_payment(
            Viewer::Seat(A),
            &PaymentQuoteRequest {
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: alternate.id,
                prefix: Selection::default(),
            },
        )
        .unwrap();
    let price = quote.price.unwrap();
    assert_eq!((price.generic, price.colored), (3, [0, 0, 0, 3, 0, 0]));
    let action = alternate.action.clone();
    let with_wrong_target = command(
        &game,
        A,
        |current| *current == action,
        vec![choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Object { object: first },
            },
        )],
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&with_wrong_target).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());

    let legal = command(&game, A, |current| *current == action, vec![]);
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, legal);
    let held = game.snapshot();
    let paid = stack(held.state())[0].paid_cost.as_ref().unwrap();
    assert_eq!(paid.announced_source, physical);
    assert_eq!(paid.declaration.cast_method, CastMethod::Overload);
    let mut restored = Game::restore(catalog, held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    let finish = game.snapshot();
    for defeated in [first, second] {
        assert_eq!(
            finish.state().card(defeated.id).unwrap().zone,
            Zone::Graveyard
        );
    }
    assert_eq!(finish.state().card(own.id).unwrap().zone, Zone::Battlefield);
    for command in &journal[1..] {
        restored.submit(command).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&finish).unwrap(),
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
}

#[test]
#[ignore = "requires the reviewed shared V5 card artifact"]
fn native_rules_flags_keep_declared_price_and_priority_authority_distinct() {
    use _np_rules_native::game::actions::QuotedManaPrice;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed V5 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let authoritative = QuotedManaPrice {
        generic: 0,
        colored: [0, 0, 0, 1, 0, 0],
    };
    let wrong_echo = QuotedManaPrice {
        generic: 1,
        colored: [0; 6],
    };
    let mut observed=Vec::new();

    for strict in [true, false] {
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: format!("state-fields-strict-{strict}"),
                seed: 19,
                first_player: A,
                config: GameConfig {
                    strict_mana: strict,
                    strict_timing: strict,
                    ..GameConfig::default()
                },
                players: [A, B]
                    .into_iter()
                    .map(|seat| FixturePlayer {
                        label: format!("Pilot {}", seat.0),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    card("Mountain", A, Zone::Battlefield),
                    card("Lightning Bolt", A, Zone::Hand),
                    card("Forest", B, Zone::Battlefield),
                    card("Forest", B, Zone::Battlefield),
                    card("Island", B, Zone::Hand),
                    card("Grizzly Bears", B, Zone::Hand),
                ],
            },
        )
        .unwrap();
        let bolt = source(&game, &definition("Lightning Bolt"));
        let bears = source(&game, &definition("Grizzly Bears"));
        let cast = command(
            &game,
            A,
            |action| matches!(action,Action::Cast{source,..} if *source==bolt),
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Player { seat: B },
                },
            )],
        );
        let before = game.snapshot();
        let before_wire = serde_json::to_vec(&before).unwrap();
        let initial = serde_json::to_value(&before).unwrap();
        let config = &initial["state"]["config"];
        for field in ["strict_mana", "strict_timing"] {
            if strict {
                assert!(config.get(field).is_none());
            } else {
                assert_eq!(config[field], false);
            }
        }
        let echo = game.submit_with_declared_price(&cast, Some(wrong_echo));
        let echoed_error=echo.as_ref().err().map(|error|error.code.clone());
        let after_echo=game.snapshot();
        if strict {
            assert_eq!(echo.unwrap_err().code, ErrorCode::InvalidSelection);
            assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before_wire);
            game.submit_with_declared_price(&cast, Some(authoritative))
                .unwrap();
        } else {
            echo.unwrap();
        }
        let held = game.snapshot();
        assert_eq!(
            stack(held.state())[0]
                .paid_cost
                .as_ref()
                .unwrap()
                .mana_spent,
            authoritative.colored
        );
        game = Game::restore(catalog.clone(), held.clone()).unwrap();
        assert_eq!(game.trusted_state().config().strict_mana, strict);
        assert_eq!(game.trusted_state().config().strict_timing, strict);
        let restored=game.snapshot();
        pass(&mut game, &mut Vec::new(), A);
        let opponent = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
        let bear_cast =
            |action: &Action| matches!(action,Action::Cast{source,..} if *source==bears);
        assert_eq!(
            opponent.offers.iter().any(|offer| bear_cast(&offer.action)),
            !strict
        );
        assert!(
            !opponent
                .offers
                .iter()
                .any(|offer| matches!(offer.action, Action::PlayLand { .. }))
        );
        if !strict {
            let response = command(&game, B, bear_cast, Vec::new());
            game.submit(&response).unwrap();
            let after = game.snapshot();
            assert_eq!(
                stack(after.state())
                    .last()
                    .unwrap()
                    .paid_cost
                    .as_ref()
                    .unwrap()
                    .mana_spent,
                [0, 0, 0, 0, 2, 0]
            );
        }
        observed.push(serde_json::json!({
            "strict":strict,
            "before":initial,
            "echoed_price":wrong_echo,
            "echo_error":echoed_error,
            "after_echo":after_echo,
            "after_cast":held,
            "restored":restored,
            "opponent_priority_offer":opponent,
            "after_response":game.snapshot(),
        }));
    }
    capture_actions_field_case("actions-strict-rule-flags.json", &serde_json::json!({"cases":observed}));
}

fn advance_actions_case(
    game: &mut Game,
    tape: &mut Vec<Command>,
    action: &Action,
    slot: Option<&str>,
) {
    for _ in 0..32 {
        let actor = game.decision_owner().expect("live actor");
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        if decision.offers.iter().any(|offer| {
            &offer.action == action
                && slot.is_none_or(|slot| offer.choices.iter().any(|choice| choice.id == slot))
        }) {
            return;
        }
        if let Some(order) = decision
            .offers
            .iter()
            .flat_map(|offer| &offer.choices)
            .find(|slot| slot.id == "trigger_order")
        {
            let next = command(
                game,
                actor,
                |action| *action == Action::Choose,
                vec![ChoiceInput {
                    slot: order.id.clone(),
                    values: order.options.clone(),
                }],
            );
            apply(game, tape, next);
        } else {
            pass(game, tape, actor);
        }
    }
    panic!("action {action:?} and slot {slot:?} were not issued");
}

#[test]
#[ignore = "requires the strict V6 draw-event pack in NP_NATIVE_GAME_PACK_V6"]
fn equipped_block_pairs_offer_distinct_private_draws_through_restore() {
    use _np_rules_native::game::{
        combat::{CombatEvent, declaration_slot_id},
        events::{TriggerContext, journal},
        scheduler::StackKind,
        state::Snapshot,
    };

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V6").expect("admitted draw-event pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let card = |name: &str, owner, zone| FixtureCard {
        definition: catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "v6-actual-block-pair-optional-draw".into(),
            seed: 8193401,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .into(),
            cards: vec![
                card("Infiltration Lens", A, Zone::Battlefield),
                card("Plains", A, Zone::Battlefield),
                card("Grizzly Bears", A, Zone::Battlefield),
                card("Grizzly Bears", A, Zone::Battlefield),
                card("Grizzly Bears", B, Zone::Battlefield),
                card("Grizzly Bears", B, Zone::Battlefield),
                card("Grizzly Bears", B, Zone::Battlefield),
                card("Island", A, Zone::Library),
                card("Mountain", A, Zone::Library),
                card("Forest", A, Zone::Library),
            ],
        },
    )
    .unwrap();
    let lens = source(
        &game,
        &card("Infiltration Lens", A, Zone::Battlefield).definition,
    );
    let bears = card("Grizzly Bears", A, Zone::Battlefield).definition;
    let creatures = |seat| {
        game.trusted_state()
            .battlefield()
            .filter(|object| object.controller == seat && object.definition == bears)
            .map(|object| object.reference())
            .collect::<Vec<_>>()
    };
    let attackers = creatures(A);
    let blockers = creatures(B);
    let [wearer, other] = <[ObjectRef; 2]>::try_from(attackers).unwrap();
    let [first, second, unrelated] = <[ObjectRef; 3]>::try_from(blockers).unwrap();
    let mut tape = Vec::new();
    let target = |object| ChoiceValue::Target {
        target: Target::Object { object },
    };
    let equip = command(
        &game,
        A,
        |action| matches!(action, Action::Activate { source, .. } if *source == lens),
        vec![choose("target_0", target(wearer))],
    );
    apply(&mut game, &mut tape, equip);
    for actor in [A, B] {
        pass(&mut game, &mut tape, actor);
    }
    assert_eq!(
        _np_rules_native::game::attachments::current_object_attachment(
            game.trusted_state(),
            lens,
        )
        .unwrap()
        .unwrap()
        .recipient,
        wearer,
    );
    advance_actions_case(&mut game, &mut tape, &Action::DeclareAttackers, None);
    let attack = command(
        &game,
        A,
        |action| *action == Action::DeclareAttackers,
        [wearer, other]
            .map(|attacker| {
                choose(
                    &declaration_slot_id(attacker),
                    ChoiceValue::Target {
                        target: Target::Player { seat: B },
                    },
                )
            })
            .into(),
    );
    apply(&mut game, &mut tape, attack);
    advance_actions_case(&mut game, &mut tape, &Action::DeclareBlockers, None);
    let block = command(
        &game,
        B,
        |action| *action == Action::DeclareBlockers,
        [(first, wearer), (second, wearer), (unrelated, other)]
            .map(|(blocker, attacker)| choose(&declaration_slot_id(blocker), target(attacker)))
            .into(),
    );
    game.submit(&block).unwrap();
    tape.push(block);

    let state = game.trusted_state();
    let (block_event, pairs) = journal(state)
        .iter()
        .find_map(|event| match &event.kind {
            EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. }) => Some((event.id, pairs)),
            _ => None,
        })
        .unwrap();
    assert_eq!(pairs.len(), 3);
    let discoveries: Vec<_> = journal(state)
        .iter()
        .filter_map(|event| match &event.kind {
            EventKind::TriggerDiscovered { occurrence } if occurrence.source == Some(lens) => {
                let TriggerContext::BlockPair {
                    event: parent,
                    pair,
                } = occurrence.context
                else {
                    panic!("Lens lost its actual pair context");
                };
                assert_eq!(Some(block_event), event.cause);
                assert_eq!(parent, block_event);
                assert_eq!(occurrence.controller, A);
                let edge = &pairs[usize::try_from(pair).unwrap()];
                assert_eq!(edge.attacker, wearer);
                Some((occurrence.id, pair, edge.blocker))
            }
            _ => None,
        })
        .collect();
    assert_eq!(discoveries.len(), 2);
    assert_ne!(discoveries[0].0, discoveries[1].0);
    assert_ne!(discoveries[0].1, discoveries[1].1);
    assert!(discoveries.iter().any(|(_, _, blocker)| *blocker == first));
    assert!(discoveries.iter().any(|(_, _, blocker)| *blocker == second));

    let initial_hand = game.trusted_state().objects_in(A, Zone::Hand).len();
    let mut offered = Vec::new();
    let mut processed = Vec::new();
    for (answer, draw_delta) in [("decline", 0), ("apply", 2)] {
        advance_actions_case(
            &mut game,
            &mut tape,
            &Action::Choose,
            Some("optional_effect"),
        );
        let owner = game.observe(Viewer::Seat(A)).unwrap();
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let choice = command(
            &game,
            A,
            |action| *action == Action::Choose,
            vec![choose(
                "optional_effect",
                ChoiceValue::Option { id: answer.into() },
            )],
        );
        let held = game.snapshot();
        let resolving = stack(held.state()).last().unwrap();
        let receipt = resolving.trigger_occurrence.unwrap();
        assert_eq!(resolving.object.kind, StackKind::TriggeredAbility);
        assert_eq!(resolving.object.source, Some(lens));
        assert_eq!(resolving.object.controller, A);
        assert!(resolving.targets_checked && resolving.object.targets.is_empty());
        assert_eq!(receipt.cause, block_event);
        assert!(discoveries.iter().any(|(id, _, _)| receipt.id == *id));
        offered.push((resolving.id, receipt.id));
        let mut unrelated_pilot = choice.clone();
        unrelated_pilot.pilot = B;
        assert_eq!(
            game.submit(&unrelated_pilot).unwrap_err().code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(game.snapshot(), held);

        let mut forged = serde_json::to_value(&held).unwrap();
        let saved_stack = forged["state"]["scheduler"]["stack"]
            .as_array_mut()
            .unwrap();
        let forged_context = &mut saved_stack.last_mut().unwrap()["trigger_context"];
        assert_eq!(forged_context["kind"], "block_pair");
        forged_context["pair"] = serde_json::json!(u32::MAX);
        let forged: Snapshot = serde_json::from_value(forged).unwrap();
        assert!(Game::restore(catalog.clone(), forged).is_err());

        let mut restored = Game::restore(catalog.clone(), held.clone()).unwrap();
        assert_eq!(
            restored.observe(Viewer::Seat(A)).unwrap().decision,
            owner.decision
        );
        let resumed = restored.submit(&choice).unwrap();
        let committed = game.submit(&choice).unwrap();
        assert_eq!(resumed.events, committed.events);
        assert_eq!(game.snapshot(), restored.snapshot());
        let draws: Vec<_> = committed
            .events
            .iter()
            .filter(|event| {
                matches!(
                    event.kind,
                    EventKind::CardDrawn {
                        seat: A,
                        facts: Some(_)
                    }
                )
            })
            .collect();
        assert_eq!(draws.len(), draw_delta);
        assert_eq!(
            game.trusted_state().objects_in(A, Zone::Hand).len(),
            initial_hand + draw_delta,
        );
        processed.push((held, choice.clone(), committed.events));
        tape.push(choice);
    }
    assert_ne!(offered[0].0, offered[1].0);
    assert_ne!(offered[0].1, offered[1].1);
    assert!(stack(game.trusted_state()).is_empty());
    assert!(
        game.observe(Viewer::Seat(B))
            .unwrap()
            .player(A)
            .unwrap()
            .hand
            .iter()
            .all(|card| card.definition.is_none())
    );
    capture_actions_field_case(
        "actions-v6-actual-block-pair-optional-draw.json",
        &serde_json::json!({
            "source": lens, "block_event": block_event, "discoveries": discoveries,
            "offered": offered, "processed": processed, "commands": tape,
            "resolved": game.snapshot(),
        }),
    );
}

#[test]
#[ignore = "requires the strict V6 Path to Exile pack in NP_NATIVE_GAME_PACK_V6"]
fn exiled_objects_controller_owns_both_optional_search_grants_through_restore() {
    use _np_rules_native::game::{
        events::journal, scheduler::SchedulerEvent, state::Snapshot,
    };

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V6").expect("admitted Path to Exile pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let card = |name: &str, owner, controller, zone| FixtureCard {
        definition: catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone(),
        owner,
        controller,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "v6-exile-original-controller-optional-search".into(),
            seed: 6173001,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .into(),
            cards: vec![
                card("Path to Exile", A, A, Zone::Hand),
                card("Plains", A, A, Zone::Battlefield),
                card("Plains", A, A, Zone::Library),
                card("Grizzly Bears", A, B, Zone::Battlefield),
                card("Grizzly Bears", B, B, Zone::Library),
                card("Forest", B, B, Zone::Library),
            ],
        },
    )
    .unwrap();
    let spell = source(&game, &card("Path to Exile", A, A, Zone::Hand).definition);
    let objects = game.trusted_state();
    let target = objects
        .battlefield()
        .find(|object| object.controller == B)
        .unwrap()
        .reference();
    assert_eq!(objects.object(target).unwrap().owner, A);
    let forest = source(&game, &card("Forest", B, B, Zone::Library).definition);
    let forbidden = objects
        .card(objects.objects_in(A, Zone::Library)[0])
        .unwrap()
        .reference();
    let mut tape = Vec::new();
    let object_value = |object| ChoiceValue::Target {
        target: Target::Object { object },
    };
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast {source, ..} if *source == spell),
        vec![choose("target_0", object_value(target))],
    );
    apply(&mut game, &mut tape, cast);
    advance_actions_case(
        &mut game,
        &mut tape,
        &Action::Choose,
        Some("optional_effect"),
    );
    assert_eq!(game.decision_owner(), Some(B));
    assert!(game.observe(Viewer::Seat(A)).unwrap().decision.is_none());
    assert_eq!(
        game.trusted_state().card(target.id).unwrap().zone,
        Zone::Exile
    );
    assert_eq!(game.trusted_state().card(target.id).unwrap().controller, A);
    let may = game.snapshot();
    let stack_id = stack(may.state()).last().unwrap().id;
    let answer = |game: &Game, id: &str| {
        command(
            game,
            B,
            |action| *action == Action::Choose,
            vec![choose(
                "optional_effect",
                ChoiceValue::Option { id: id.into() },
            )],
        )
    };
    let accept = answer(&game, "apply");
    let mut wrong_chooser = accept.clone();
    wrong_chooser.pilot = A;
    assert_eq!(
        game.submit(&wrong_chooser).unwrap_err().code,
        ErrorCode::ForeignPilot
    );
    assert_eq!(game.snapshot(), may);

    let mut declined = Game::restore(catalog.clone(), may.clone()).unwrap();
    let reply = answer(&declined, "decline");
    let decline = declined.submit(&reply).unwrap();
    assert!(stack(declined.trusted_state()).is_empty());
    assert!(
        decline
            .events
            .iter()
            .all(|event| !matches!(event.kind, EventKind::LibraryShuffled { .. }))
    );
    assert_eq!(
        declined.trusted_state().object(forest).unwrap().zone,
        Zone::Library
    );

    let mut resumed_may = Game::restore(catalog.clone(), may.clone()).unwrap();
    let reopened = resumed_may.submit(&accept).unwrap();
    let issued = game.submit(&accept).unwrap();
    assert_eq!(game.snapshot(), resumed_may.snapshot());
    assert_eq!(issued.events, reopened.events);
    assert!(issued.events.iter().any(|event| matches!(
        &event.kind,
        EventKind::Scheduler(SchedulerEvent::EffectChoiceAccepted { actor: B, decision, stack, .. })
            if *decision == accept.decision_id && *stack == stack_id
    )));
    tape.push(accept);
    assert_eq!(game.decision_owner(), Some(B));
    assert!(game.observe(Viewer::Seat(A)).unwrap().decision.is_none());
    let private = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
    let slot = private.offers[0]
        .choices
        .iter()
        .find(|slot| slot.id == "selection_cards")
        .unwrap();
    assert_eq!((slot.min, slot.max), (0, 1));
    assert_eq!(slot.options, vec![object_value(forest)]);
    let search = game.snapshot();
    let pick = |object| {
        command(
            &game,
            B,
            |action| *action == Action::Choose,
            vec![choose("selection_cards", object_value(object))],
        )
    };
    let other_library = pick(forbidden);
    let chosen = pick(forest);
    assert_eq!(
        game.submit(&other_library).unwrap_err().code,
        ErrorCode::InvalidSelection,
    );
    assert_eq!(game.snapshot(), search);
    let search_bytes = serde_json::to_vec(&search).unwrap();
    let decoded: Snapshot = serde_json::from_slice(&search_bytes).unwrap();
    let mut resumed_search = Game::restore(catalog.clone(), decoded).unwrap();
    let mut empty_search = Game::restore(catalog.clone(), search.clone()).unwrap();
    let find_none = command(
        &empty_search,
        B,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: "selection_cards".into(),
            values: vec![],
        }],
    );
    let no_find = empty_search.submit(&find_none).unwrap();
    assert!(
        no_find
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::LibraryShuffled { owner: B }))
    );
    assert_eq!(
        empty_search.trusted_state().object(forest).unwrap().zone,
        Zone::Library
    );
    let resumed = resumed_search.submit(&chosen).unwrap();
    let selected = game.submit(&chosen).unwrap();
    tape.push(chosen);
    assert_eq!(selected.events, resumed.events);
    assert_eq!(game.snapshot(), resumed_search.snapshot());
    let move_at = selected
        .events
        .iter()
        .position(|event| {
            matches!(
                event.kind,
                EventKind::ZoneChanged {
                    to: Some(arrival), origin: Zone::Library, destination: Zone::Battlefield, ..
                } if arrival.id == forest.id && arrival.incarnation == forest.incarnation + 1
            )
        })
        .unwrap();
    let shuffle_at = selected
        .events
        .iter()
        .position(|event| matches!(event.kind, EventKind::LibraryShuffled { owner: B }))
        .unwrap();
    assert!(move_at < shuffle_at);
    let found = game.trusted_state().card(forest.id).unwrap();
    assert_eq!(
        (found.zone, found.controller, found.tapped),
        (Zone::Battlefield, B, true)
    );
    assert_eq!(
        game.trusted_state().object(forbidden).unwrap().zone,
        Zone::Library
    );
    assert!(stack(game.trusted_state()).is_empty());
    assert_eq!(
        journal(game.trusted_state())
            .iter()
            .filter(|event| matches!(event.kind, EventKind::LibraryShuffled { .. }))
            .count(),
        1,
    );
    capture_actions_field_case(
        "actions-v6-actual-affected-controller-optional-search.json",
        &serde_json::json!({
            "original_target": target, "target_owner": A, "searching_controller": B,
            "may": may, "decline": decline.events, "search": search, "fail_to_find": no_find.events,
            "committed": selected.events, "commands": tape, "resolved": game.snapshot(),
        }),
    );
}

#[test]
#[ignore = "requires the admitted V6 spell-ledger pack in NP_NATIVE_GAME_PACK_V6"]
fn current_cast_places_and_announces_targets_before_actual_funding() {
    use _np_rules_native::game::actions::{spell_mana_spent, spell_treasure_mana_spent};
    use _np_rules_native::game::events::{EventScope, event_scope, event_time, final_mana_sources, journal};
    use _np_rules_native::game::scheduler::SchedulerEvent;

    const UNSUMMON: &str = "837182db-1bf3-4a2c-bd01-1af9d9873561";
    const ISLAND: &str = "b2c6aa39-2d2a-459c-a555-fb48ba993373";
    const GRIZZLY_BEARS: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V6").expect("admitted spell ledger pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    assert_eq!(catalog.schema_version(), 6);
    let fixture_card = |definition: &str, seat, zone| FixtureCard {
        definition: definition.into(),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "state-field-original-targeted-cast".into(),
            seed: 3401,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .map(|actor| FixturePlayer {
                    label: format!("Pilot {}", actor.0),
                    life: 40,
                })
                .into(),
            cards: vec![
                fixture_card(UNSUMMON, A, Zone::Hand),
                fixture_card(ISLAND, A, Zone::Battlefield),
                fixture_card(GRIZZLY_BEARS, B, Zone::Battlefield),
            ],
        },
    )
    .unwrap();
    let old_source = source(&game, UNSUMMON);
    let actual_mana_source = source(&game, ISLAND);
    let bear = source(&game, GRIZZLY_BEARS);
    let wanted =
        |action: &Action| matches!(action, Action::Cast {source,..} if *source == old_source);
    let target = ChoiceValue::Target {
        target: Target::Object { object: bear },
    };
    let accepted = command(&game, A, wanted, vec![choose("target_0", target)]);
    let rejected = command(
        &game,
        A,
        wanted,
        vec![choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Player { seat: B },
            },
        )],
    );
    let before = game.snapshot();
    let before_bytes = serde_json::to_vec(&before).unwrap();
    let mut partial = accepted.clone();
    partial.selection.choices.clear();
    let partial_error = game.submit(&partial).unwrap_err();
    assert_eq!(ErrorCode::InvalidSelection, partial_error.code);
    assert_eq!(before_bytes, serde_json::to_vec(&game.snapshot()).unwrap());
    let rejected_reason = game.submit(&rejected).unwrap_err().code;
    assert_eq!(ErrorCode::InvalidSelection, rejected_reason);
    assert_eq!(before_bytes, serde_json::to_vec(&game.snapshot()).unwrap());
    let mut wrong_pilot = accepted.clone();
    wrong_pilot.pilot = B;
    assert_eq!(
        ErrorCode::ForeignPilot,
        game.submit(&wrong_pilot).unwrap_err().code
    );
    assert_eq!(before_bytes, serde_json::to_vec(&game.snapshot()).unwrap());

    game.submit(&accepted).unwrap();
    let state = game.trusted_state();
    let item = stack(state).last().unwrap();
    let stack_source = item.object.source.unwrap();
    assert_eq!(stack_source.id, old_source.id);
    assert_eq!(stack_source.incarnation, old_source.incarnation + 1);
    let position = |witness: &dyn Fn(&EventKind) -> bool| {
        let mut matches = journal(state).iter().filter(|row| witness(&row.kind));
        let event = matches.next().unwrap();
        assert!(matches.next().is_none());
        event
    };
    let arrived = position(&|kind| {
        matches!(kind, EventKind::ZoneChanged {
        to: Some(to), origin: Zone::Hand, destination: Zone::Stack, ..
    } if *to == stack_source)
    });
    let placed = position(&|kind| {
        matches!(kind, EventKind::Scheduler(SchedulerEvent::SpellPlaced {
        stack, actor: A, source,
    }) if *stack == item.id && *source == stack_source)
    });
    let targeted = position(&|kind| {
        matches!(kind, EventKind::TargetsAnnounced {
        stack, actor: A, source, targets, ..
    } if *stack == item.id && *source == stack_source && targets == &item.object.targets)
    });
    let mana = position(&|kind| {
        matches!(kind, EventKind::ManaProduced { source, seat: A, .. }
        if *source == actual_mana_source)
    });
    let cast = position(&|kind| {
        matches!(kind, EventKind::SpellCast { source, seat: A, .. }
        if *source == stack_source)
    });
    let added = position(&|kind| {
        matches!(kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack, controller: A, .. })
        if *stack == item.id)
    });
    let order = [arrived.id, placed.id, targeted.id, mana.id, cast.id, added.id];
    assert!(order.windows(2).all(|events| events[0] < events[1]));
    assert_eq!(Some(arrived.id), placed.cause);
    assert_eq!(Some(placed.id), targeted.cause);
    assert_eq!(Some(cast.id), item.action_announcement);
    assert_eq!(Some(cast.id), added.cause);
    assert_eq!(EventScope::Internal, event_scope(placed));
    assert_eq!(EventScope::Internal, event_scope(targeted));
    assert_eq!(EventScope::Public, event_scope(cast));
    assert!(order.iter().all(|&id| event_time(state, id).unwrap().revision == state.revision()));
    assert!(matches!(&targeted.kind, EventKind::TargetsAnnounced { permanents, .. }
        if permanents.len() == 1 && permanents[0].object == bear && permanents[0].controller == B));
    let mut projections = Vec::new();
    for viewer in [Viewer::Seat(A), Viewer::Seat(B), Viewer::Spectator] {
        for page in [
            game.event_page(viewer, 0, 200, false, None).unwrap(),
            game.trace_page(viewer, 0, 200, false, None).unwrap(),
        ] {
            let projection = serde_json::to_value(page).unwrap();
            let rows = projection["events"].as_array().unwrap();
            assert!(rows.iter().any(|row| row["id"] == cast.id.0));
            assert!(rows.iter().all(|row| row["id"] != placed.id.0 && row["id"] != targeted.id.0));
            projections.push(projection);
        }
    }
    let blue = [0, 1, 0, 0, 0, 0];
    assert_eq!(Some((stack_source, blue)), spell_mana_spent(item));
    assert_eq!(Some(0), spell_treasure_mana_spent(state, item).unwrap());
    let [actual] = final_mana_sources(state, cast.id).unwrap() else {
        panic!("expected exactly the real Island's final debit");
    };
    assert_eq!(
        (actual_mana_source, Some(mana.id), blue),
        (actual.source, actual.production_event, actual.amounts)
    );

    let paid = game.snapshot();
    let reject_forgery = |id, forge: &dyn Fn(&mut serde_json::Value)| {
        let mut raw = serde_json::to_value(&paid).unwrap();
        let event = raw["state"]["events"]["journal"].as_array_mut().unwrap().iter_mut()
            .find(|event| event["id"] == id).unwrap();
        forge(&mut event["kind"]["data"]);
        let forged = serde_json::from_value(raw).unwrap();
        let Err(error) = Game::restore(catalog.clone(), forged) else {
            panic!("forged cast receipt was restored");
        };
        assert_eq!(ErrorCode::InvalidState, error.code);
        error
    };
    let controller_forgery = reject_forgery(targeted.id.0, &|data| {
        data["permanents"][0]["controller"] = serde_json::json!(A);
    });
    let debit_forgery = reject_forgery(cast.id.0, &|data| {
        data["spent_sources"][0]["production_event"] = serde_json::json!(targeted.id);
    });
    let mut resumed = Game::restore(catalog, paid.clone()).unwrap();
    assert_eq!(paid, resumed.snapshot());
    for actor in [A, B] {
        let mut tape = Vec::new();
        pass(&mut game, &mut tape, actor);
        pass(&mut resumed, &mut Vec::new(), actor);
    }
    assert_eq!(game.snapshot(), resumed.snapshot());
    let finished = game.trusted_state();
    assert_eq!(Zone::Hand, finished.card(bear.id).unwrap().zone);
    assert_eq!([0; 6], finished.player(A).unwrap().mana);
    assert!(stack(finished).is_empty());
    capture_actions_field_case(
        "actions-v6-placed-targeted-paid-cast.json",
        &serde_json::json!({
            "source": old_source, "stack_source": stack_source, "target": bear,
            "ordered_receipt_ids": order, "prior": before, "paid": paid,
            "partial_error": partial_error, "rejected_reason": rejected_reason,
            "rejected_controller_forgery": controller_forgery, "rejected_debit_forgery": debit_forgery,
            "projections": projections, "resolved": game.snapshot(),
            "restored_resolved": resumed.snapshot(),
        }),
    );
}

mod v6_actions_tests {
    use super::{A, B, apply, choose, command, pass, source};
    use _np_rules_native::game::actions::{OfferedCastRoute, offered_cast_route};
    use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroupId};
    use _np_rules_native::game::artifacts::activation_requirements::{
        ActivationPriceOption, ActivationUseLimit, PriceOptionId, SourceCounterCost,
    };
    use _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage;
    use _np_rules_native::game::artifacts::cast_permissions::CastMethod;
    use _np_rules_native::game::artifacts::entry::IntrinsicCounterType;
    use _np_rules_native::game::artifacts::quantity::AmountExpr;
    use _np_rules_native::game::artifacts::recipient::{DamageBatch, RecipientRef};
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, CardDefinition, CardProvenance,
        CardType, CastPermission, Catalog, ControllerRelation, CounterKind, EntryRule,
        LibraryInstruction, ManaColor, ManaCost, ManaOutput, ModeDefinition, ModeId,
        ObjectPredicate, Operation, TargetGroup, TargetRequirement,
    };
    use _np_rules_native::game::events::{EventKind, journal};
    use _np_rules_native::game::layers::Modifier;
    use _np_rules_native::game::scheduler::stack;
    use _np_rules_native::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Snapshot, Zone,
    };
    use _np_rules_native::game::wire::{
        Action, ChoiceInput, ChoiceValue, Command, ErrorCode, Selection, Target, Viewer,
    };
    use _np_rules_native::game::Game;
    use ring::digest::{SHA256, digest};
    use serde_json::{Value, json};
    use std::fmt::Write as _;
    use std::sync::Arc;

    fn pin64() -> String {
        "b".repeat(64)
    }

    fn uuid(n: u32) -> String {
        format!("70000000-0000-4000-8000-{n:012x}")
    }

    fn write_canonical(value: &Value, out: &mut Vec<u8>) {
        match value {
            Value::Object(map) => {
                out.push(b'{');
                let mut fields: Vec<_> = map.iter().collect();
                fields.sort_unstable_by(|(l, _), (r, _)| l.cmp(r));
                for (i, (k, v)) in fields.into_iter().enumerate() {
                    if i != 0 {
                        out.push(b',');
                    }
                    serde_json::to_writer(&mut *out, k).unwrap();
                    out.push(b':');
                    write_canonical(v, out);
                }
                out.push(b'}');
            }
            Value::Array(items) => {
                out.push(b'[');
                for (i, v) in items.iter().enumerate() {
                    if i != 0 {
                        out.push(b',');
                    }
                    write_canonical(v, out);
                }
                out.push(b']');
            }
            _ => serde_json::to_writer(out, value).unwrap(),
        }
    }

    fn sha256_canonical(value: &Value, omit: Option<&str>) -> String {
        let mut owned = value.clone();
        if let Some(field) = omit {
            owned.as_object_mut().unwrap().remove(field);
        }
        let mut bytes = Vec::new();
        write_canonical(&owned, &mut bytes);
        let mut hex = String::with_capacity(64);
        for byte in digest(&SHA256, &bytes).as_ref() {
            write!(&mut hex, "{byte:02x}").unwrap();
        }
        hex
    }

    fn zero_mana() -> ManaCost {
        ManaCost {
            generic: 0,
            colored: [0; 6],
        }
    }

    fn mana(generic: u16, color: Option<(ManaColor, u16)>) -> ManaCost {
        let mut colored = [0u16; 6];
        if let Some((c, n)) = color {
            colored[c.index()] = n;
        }
        ManaCost { generic, colored }
    }

    fn source_pin() -> CardProvenance {
        let p = pin64();
        CardProvenance {
            oracle_source_hash: p.clone(),
            rulings_source_hash: p.clone(),
            card_program_fingerprint: p,
            commander_legal: true,
        }
    }

    fn op_has_scry(op: &Operation) -> bool {
        match op {
            Operation::Library {
                instruction: LibraryInstruction::Scry { count },
            } => *count > 0,
            Operation::Sequence { body } => body.iter().any(op_has_scry),
            Operation::Conditional {
                then_body,
                else_body,
                ..
            } => then_body.iter().any(op_has_scry) || else_body.iter().any(op_has_scry),
            Operation::OptionalControlled { optional } => optional.body.iter().any(op_has_scry),
            _ => false,
        }
    }

    fn ability_has_scry(ability: &AbilityDefinition) -> bool {
        ability.instructions.iter().any(op_has_scry)
            || ability
                .modes
                .iter()
                .any(|mode| mode.instructions.iter().any(op_has_scry))
    }

    fn build_v6_catalog(cards: &[CardDefinition]) -> Arc<Catalog> {
        let raw_cards: Vec<Value> = cards
            .iter()
            .map(|c| serde_json::to_value(c).unwrap())
            .collect();
        let profile = "commander_review";
        let programs: Vec<(&str, &str)> = cards
            .iter()
            .map(|c| (c.id.as_str(), c.source.card_program_fingerprint.as_str()))
            .collect();
        let card_programs_sha256 = sha256_canonical(
            &json!({ "profile": profile, "programs": programs }),
            None,
        );
        let p = pin64();
        let mut pack = json!({
            "schema_version": 6,
            "provenance": {
                "source_revision": "0".repeat(40),
                "compiler_version": "oracle-ir-v6-test",
                "card_program_schema_version": 2,
                "profile": profile,
                "rules_source_sha256": p,
                "oracle_source_sha256": p,
                "rulings_source_sha256": p,
                "capability_registry_fingerprint": p,
                "capability_evidence_fingerprint": p,
                "authoring_inputs_sha256": p,
                "producer_extension_sha256": p,
                "profile_receipt": {
                    "profile": profile,
                    "card_programs_sha256": card_programs_sha256,
                },
            },
            "cards": raw_cards,
            "decks": [],
            "token_definitions": [],
        });
        let mut card_slots = Vec::with_capacity(cards.len());
        for (card, raw_card) in cards.iter().zip(pack["cards"].as_array().unwrap()) {
            let mut slots = Vec::new();
            for (ability, raw_ability) in card
                .abilities
                .iter()
                .zip(raw_card["abilities"].as_array().unwrap())
            {
                let cycling = matches!(
                    &ability.kind,
                    AbilityKind::Activated { activation }
                        if activation.access == ActivationAccess::CyclingHand
                );
                slots.push(json!({
                    "key": ability.id,
                    "face_id": "front",
                    "source_line": 1,
                    "representation": {
                        "kind": "ability",
                        "keywords": [],
                        "equip": false,
                        "scry": ability_has_scry(ability),
                        "cycling": cycling,
                        "wire_sha256": sha256_canonical(raw_ability, None),
                    },
                }));
            }
            if !card.keywords.is_empty() {
                slots.push(json!({
                    "key": format!("{}:printed:front", card.id),
                    "face_id": "front",
                    "source_line": 1,
                    "representation": {
                        "kind": "printed_keywords",
                        "keywords": card.keywords,
                        "equip": false,
                    },
                }));
            }
            card_slots.push(json!({
                "oracle_id": card.id,
                "card_program_fingerprint": card.source.card_program_fingerprint,
                "stock_preflight_program_fingerprint": p,
                "implicit_permanent_spell": false,
                "slots": slots,
            }));
        }
        let mut receipt = json!({
            "schema_version": 1,
            "stock_preflight_schema_version": 3,
            "profile": profile,
            "cards": card_slots,
        });
        receipt["receipt_sha256"] = sha256_canonical(&receipt, None).into();
        pack["source_slots"] = receipt;
        pack["fingerprint"] = sha256_canonical(&pack, None).into();
        Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
    }

    fn base_card(id: String, name: &str, card_types: Vec<CardType>) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id,
            name: name.into(),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(zero_mana()),
            aura_enchant: None,
            abilities: Vec::new(),
            source: source_pin(),
            saga_final_chapter: None,
        }
    }

    fn spell_ab(
        id: &str,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::Spell,
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn perm_ab(id: &str, permission: CastPermission) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::CastPermission { permission },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn mountain(n: u32) -> CardDefinition {
        let mut c = base_card(uuid(n), "Mountain", vec![CardType::Land]);
        c.basic = true;
        c.mana_cost = None;
        c.subtypes = vec!["mountain".into()];
        c.color_identity = vec![ManaColor::Red];
        c.abilities.push(AbilityDefinition {
            id: format!("{}:mana:0", c.id),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source: true,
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
                    result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0])),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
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
        c
    }

    fn creature_def(n: u32, name: &str, power: i32, toughness: i32) -> CardDefinition {
        let mut c = base_card(uuid(n), name, vec![CardType::Creature]);
        c.power = Some(power);
        c.toughness = Some(toughness);
        c.mana_cost = Some(mana(1, None));
        c.abilities
            .push(spell_ab(&format!("{}:spell:front", c.id), vec![], vec![]));
        c
    }

    fn fc(def: &CardDefinition, seat: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: def.id.clone(),
            owner: seat,
            controller: seat,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn start_game(catalog: Arc<Catalog>, game_id: &str, cards: Vec<FixtureCard>) -> Game {
        Game::from_checked_fixture(
            catalog,
            Fixture {
                game_id: game_id.into(),
                seed: 2026,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B]
                    .into_iter()
                    .map(|seat| FixturePlayer {
                        label: format!("Pilot {}", seat.0),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap()
    }

    fn command_route(
        game: &Game,
        actor: SeatId,
        route: OfferedCastRoute,
        target_source: ObjectRef,
        choices: Vec<ChoiceInput>,
    ) -> Command {
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| {
                matches!(offer.action, Action::Cast { source, .. } if source == target_source)
                    && offered_cast_route(offer) == Some(route)
            })
            .unwrap_or_else(|| panic!("route {route:?} not offered in {:?}", decision.offers));
        Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection { choices },
        }
    }

    fn tap_all_mountains(game: &mut Game, tape: &mut Vec<Command>, mountain_id: &str, seat: SeatId) {
        let refs: Vec<ObjectRef> = game
            .snapshot()
            .state()
            .cards()
            .filter(|c| c.definition == mountain_id && c.controller == seat && !c.tapped)
            .map(|c| c.reference())
            .collect();
        for land in refs {
            let cmd = command(
                game,
                seat,
                |a| matches!(a, Action::Activate { source, .. } if *source == land),
                vec![],
            );
            apply(game, tape, cmd);
        }
    }

    #[test]
    fn bounded_announced_x_quotes_exact_child_then_declares_legal_target() {
        use _np_rules_native::game::artifacts::instruction::{BoundedHandCastLimit, BoundedHandCastOrigin};
        use _np_rules_native::game::artifacts::quantity::BoundAmountRef;
        let mut parent = base_card(uuid(874), "Announced bounded parent", vec![CardType::Sorcery]);
        let mut spell = spell_ab(&format!("{}:spell:front", parent.id), vec![],
            vec![Operation::BoundedHandCast {
                origin: BoundedHandCastOrigin::ControllerHand,
                limit: BoundedHandCastLimit::Amount(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
                types_any: vec![], exclude_land: true, or_put_land_onto_battlefield: false,
            }]);
        spell.costs = Some(_np_rules_native::game::artifacts::cost::CostSpec {
            x_units: 1, ..Default::default()
        });
        parent.abilities.push(spell);
        let mut child = base_card(uuid(875), "Zero-cost child", vec![CardType::Instant]);
        child.abilities.push(spell_ab(&format!("{}:spell:front", child.id),
            vec![TargetRequirement::OpponentPlayer],
            vec![Operation::Damage { target: 0, amount: 2 }]));
        let mut above = base_card(uuid(876), "Above the ceiling", vec![CardType::Instant]);
        above.mana_cost = Some(mana(1, None));
        above.abilities.push(spell_ab(&format!("{}:spell:front", above.id), vec![],
            vec![Operation::GainLife { amount: 1 }]));
        let catalog = build_v6_catalog(&[parent.clone(), child.clone(), above.clone()]);
        let mut game = start_game(catalog.clone(), "bounded-x-targeted", vec![
            fc(&parent, A, Zone::Hand), fc(&child, A, Zone::Hand), fc(&above, A, Zone::Hand),
        ]);
        let initial = game.snapshot();
        let mut tape = Vec::new();
        let parent_ref = source(&game, &parent.id);
        let child_ref = source(&game, &child.id);
        let above_ref = source(&game, &above.id);
        let cast = command(&game, A, |act| matches!(act, Action::Cast { source, .. } if *source == parent_ref),
            vec![choose("x", ChoiceValue::Number { value: 0 })]);
        apply(&mut game, &mut tape, cast);
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        let held = game.snapshot();
        let parent_id = stack(held.state())[0].id;
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        assert!(decision.offers.iter().any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == child_ref)));
        assert!(!decision.offers.iter().any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == above_ref)));
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        restore_eq(catalog.clone(), &game);
        let select = |game: &Game, seat: SeatId| command(game, A,
            |act| matches!(act, Action::Cast { source, .. } if *source == child_ref),
            vec![choose("target_0", ChoiceValue::Target { target: Target::Player { seat } })]);
        let forged = select(&game, A);
        let before = snapshot_bytes(&game);
        assert!(game.submit(&forged).is_err());
        assert_eq!(snapshot_bytes(&game), before);
        let legal = select(&game, B);
        let events = apply(&mut game, &mut tape, legal);
        let cast_index = events.iter().position(|event| matches!(event, EventKind::SpellCast {
            source, origin: Zone::Hand, targets, ..
        } if source.id == child_ref.id && targets.as_slice() == [Target::Player { seat: B }])).unwrap();
        let parent_index = events.iter().position(|event| matches!(event,
            EventKind::Scheduler(_np_rules_native::game::scheduler::SchedulerEvent::StackResolved { stack })
                if *stack == parent_id)).unwrap();
        assert!(cast_index < parent_index);
        let after = game.snapshot();
        assert_eq!(stack(after.state()).len(), 1);
        assert_eq!(stack(after.state())[0].paid_cost.as_ref().unwrap().mana_spent, [0; 6]);
        restore_eq(catalog.clone(), &game);
        let mut replay = Game::restore(catalog, initial).unwrap();
        for reply in tape { replay.submit(&reply).unwrap(); }
        assert_eq!(snapshot_bytes(&replay), snapshot_bytes(&game));
    }

    fn bounded_op(command_zone: bool) -> Operation {
        use _np_rules_native::game::artifacts::instruction::{
            BoundedHandCastLimit, BoundedHandCastOrigin,
        };
        Operation::BoundedHandCast {
            origin: if command_zone {
                BoundedHandCastOrigin::ControllerCommandCommander
            } else {
                BoundedHandCastOrigin::ControllerHand
            },
            limit: if command_zone {
                BoundedHandCastLimit::None
            } else {
                BoundedHandCastLimit::Amount(AmountExpr::Fixed(3))
            },
            types_any: vec![],
            exclude_land: true,
            or_put_land_onto_battlefield: false,
        }
    }

    #[test]
    fn bounded_combat_cast_offers_only_the_owned_commander() {
        use _np_rules_native::game::artifacts::TriggerEvent;
        use _np_rules_native::game::events::{
            Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing,
        };
        use _np_rules_native::game::combat::declaration_slot_id;
        use _np_rules_native::game::artifacts::Keyword;
        let mut attacker = creature_def(541, "Combat source", 2, 2);
        attacker.keywords = vec![Keyword::Haste];
        let mut trigger = spell_ab(&format!("{}:trigger:front:1", attacker.id), vec![], vec![bounded_op(true)]);
        trigger.kind = AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                timing: Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player, opponents_only: false,
                },
                limit: None, intervening: None,
            }),
        };
        attacker.abilities.push(trigger);
        let mut commander = creature_def(542, "Commander", 5, 5);
        commander.legendary = true;
        commander.mana_cost = Some(mana(6, None));
        let mut opposing = creature_def(543, "Other commander", 4, 4);
        opposing.legendary = true;
        let spare = creature_def(544, "Hand creature", 2, 2);
        let catalog = build_v6_catalog(&[attacker.clone(), commander.clone(), opposing.clone(), spare.clone()]);
        let mut own = fc(&commander, A, Zone::Command);
        own.commander = true;
        let mut foreign = fc(&opposing, B, Zone::Command);
        foreign.commander = true;
        let mut game = start_game(catalog.clone(), "bounded-command-resolution", vec![
            fc(&attacker, A, Zone::Battlefield), own, foreign, fc(&spare, A, Zone::Hand),
        ]);
        let initial = game.snapshot();
        let mut tape = Vec::new();
        let att = source(&game, &attacker.id);
        let chosen = source(&game, &commander.id);
        let designation = initial.state().card(chosen.id).unwrap().commander.unwrap();
        for _ in 0..32 {
            let pilot = game.decision_owner().unwrap();
            let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
            if decision.offers.iter().any(|offer|
                offer.choices.iter().any(|slot| slot.id == "bounded_hand_cast"))
            {
                break;
            }
            if decision.offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
                let attack = command(&game, A, |a| *a == Action::DeclareAttackers, vec![
                    choose(&declaration_slot_id(att), ChoiceValue::Target { target: Target::Player { seat: B } }),
                ]);
                apply(&mut game, &mut tape, attack);
            } else if decision.offers.iter().any(|offer| offer.action == Action::DeclareBlockers) {
                let block = command(&game, B, |a| *a == Action::DeclareBlockers, vec![]);
                apply(&mut game, &mut tape, block);
            } else {
                pass(&mut game, &mut tape, pilot);
            }
        }
        let held = game.snapshot();
        let parent_id = stack(held.state()).last().unwrap().id;
        let offered = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let cast_sources: Vec<_> = offered.offers.iter().filter_map(|offer| match offer.action {
            Action::Cast { source, .. } => Some(source),
            _ => None,
        }).collect();
        assert_eq!(cast_sources, vec![chosen]);
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        restore_eq(catalog.clone(), &game);
        let cast = command(&game, A, |action| matches!(action, Action::Cast { source, .. } if *source == chosen), vec![]);
        let events = apply(&mut game, &mut tape, cast);
        let committed = events.iter().position(|event| matches!(event, EventKind::SpellCast {
            source, origin: Zone::Command, ..
        } if source.id == chosen.id)).unwrap();
        let parent_resolution = events.iter().position(|event| matches!(event,
            EventKind::Scheduler(_np_rules_native::game::scheduler::SchedulerEvent::StackResolved { stack })
                if *stack == parent_id)).unwrap();
        assert!(committed < parent_resolution);
        let saved = game.snapshot();
        let child = stack(saved.state()).last().unwrap();
        assert_eq!(child.paid_cost.as_ref().unwrap().announced_source, chosen);
        assert_eq!(saved.state().card(chosen.id).unwrap().commander, Some(designation));
        assert_eq!(saved.state().card(chosen.id).unwrap().zone, Zone::Stack);
        let mut replay = Game::restore(catalog.clone(), initial).unwrap();
        for reply in tape { replay.submit(&reply).unwrap(); }
        assert_eq!(snapshot_bytes(&replay), snapshot_bytes(&game));
        restore_eq(catalog, &game);
    }

    #[test]
    fn outside_owners_hand_counter_offers_only_the_committed_outside_cast() {
        use _np_rules_native::game::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};
        let mountain = mountain(6761);
        let mut original = base_card(uuid(6762), "Origin fixture", vec![CardType::Instant]);
        original.abilities = vec![
            spell_ab(&format!("{}:spell:front", original.id), vec![], vec![Operation::GainLife { amount: 1 }]),
            perm_ab(&format!("{}:perm:flashback", original.id),
                CastPermission::Flashback { mana: mana(0, Some((ManaColor::Red, 1))), life_payment: 0 }),
        ];
        let mut counter = base_card(uuid(6763), "Origin-bound counter fixture", vec![CardType::Instant]);
        counter.abilities.push(spell_ab(&format!("{}:spell:front", counter.id),
            vec![TargetRequirement::StackSpell { exclude_self: true, predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                target_predicate: Some(TargetPredicateFilter::StackItem(StackItemFilter::NotCastFromOwnersHand)),
                ..ObjectPredicate::default()
            }) }], vec![Operation::CounterStackTarget {
                target: 0, destination: _np_rules_native::game::artifacts::instruction::CounterTargetDestination::Graveyard,
            }]));
        let catalog = build_v6_catalog(&[mountain.clone(), original.clone(), counter.clone()]);
        for origin in [Zone::Hand, Zone::Graveyard] {
            let mut game = start_game(catalog.clone(), "stack-origin-condition", vec![
                fc(&mountain, A, Zone::Battlefield), fc(&original, A, origin), fc(&counter, B, Zone::Hand),
            ]);
            let initial = game.snapshot();
            let original_ref = source(&game,&original.id);
            let counter_ref = source(&game,&counter.id);
            let mut tape = Vec::new();
            let cast = if origin == Zone::Graveyard {
                tap_all_mountains(&mut game, &mut tape, &mountain.id, A);
                command_route(&game,A,OfferedCastRoute::Flashback,original_ref,vec![])
            } else {
                command(&game,A,|action| matches!(action,Action::Cast {source,..} if *source==original_ref),vec![])
            };
            apply(&mut game, &mut tape, cast);
            pass(&mut game, &mut tape, A);
            let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
            let available = decision.offers.iter().any(|offer|
                matches!(offer.action,Action::Cast{source,..} if source==counter_ref));
            assert_eq!(available,origin==Zone::Graveyard);
            if available {
                let held=game.snapshot();
                let target=stack(held.state())[0].id;
                let reply=command(&game,B,|action|matches!(action,Action::Cast{source,..} if *source==counter_ref),
                    vec![choose("target_0",ChoiceValue::Target{target:Target::Stack{stack:target}})]);
                apply(&mut game,&mut tape,reply);
                pass(&mut game,&mut tape,B);
                pass(&mut game,&mut tape,A);
                assert_eq!(game.snapshot().state().card(original_ref.id).unwrap().zone,Zone::Exile);
                assert_eq!(game.snapshot().state().player(A).unwrap().life,40);
                let mut replay=Game::restore(catalog.clone(),initial).unwrap();
                for cmd in tape { replay.submit(&cmd).unwrap(); }
                assert_eq!(snapshot_bytes(&replay),snapshot_bytes(&game));
            }
            restore_eq(catalog.clone(),&game);
        }
    }

    #[test]
    fn counter_controller_cast_lock_runs_when_the_legal_spell_cannot_be_countered() {
        use _np_rules_native::game::artifacts::instruction::{CastPermissionGrant, CounterTargetDestination};
        let mut original=base_card(uuid(6770),"Uncounterable fixture",vec![CardType::Instant]);
        original.abilities=vec![
            spell_ab(&format!("{}:spell:front",original.id),vec![],vec![Operation::GainLife {amount:1}]),
            perm_ab(&format!("{}:perm:uncounterable",original.id),CastPermission::CannotBeCountered)
        ];
        let mut response=base_card(uuid(6771),"Counter with controller rider",vec![CardType::Instant]);
        response.abilities.push(spell_ab(&format!("{}:spell:front",response.id),
            vec![TargetRequirement::StackSpell {exclude_self:true,predicate:None}],
            vec![Operation::CounterStackFollowup {target:0,destination:CounterTargetDestination::Graveyard,
                guard:None,follow_if_uncounterable:true,body:vec![Operation::GrantCastPermission {
                    grant:CastPermissionGrant::ProhibitCounterTargetControllerSpellsThisTurn
                }]}]));
        let mut other=base_card(uuid(6772),"Controller's other instant",vec![CardType::Instant]);
        other.abilities.push(spell_ab(&format!("{}:spell:front",other.id),vec![],vec![Operation::GainLife{amount:1}]));
        let catalog=build_v6_catalog(&[original.clone(),response.clone(),other.clone()]);
        let mut game=start_game(catalog.clone(),"counter-legal-uncounterable-lock",vec![
            fc(&original,A,Zone::Hand),fc(&response,B,Zone::Hand),fc(&other,A,Zone::Hand),
        ]);
        let initial=game.snapshot();
        let original_ref=source(&game,&original.id);
        let response_ref=source(&game,&response.id);
        let other_ref=source(&game,&other.id);
        let mut tape=Vec::new();
        let cast=command(&game,A,|act|matches!(act,Action::Cast{source,..} if *source==original_ref),vec![]);
        apply(&mut game,&mut tape,cast);
        pass(&mut game,&mut tape,A);
        let held=game.snapshot();
        let stack_id=stack(held.state())[0].id;
        let cast=command(&game,B,|act|matches!(act,Action::Cast{source,..} if *source==response_ref),
            vec![choose("target_0",ChoiceValue::Target{target:Target::Stack{stack:stack_id}})]);
        apply(&mut game,&mut tape,cast);
        pass(&mut game,&mut tape,B);
        pass(&mut game,&mut tape,A);
        let live=game.snapshot();
        assert_eq!(stack(live.state()).len(),1);
        assert_eq!(stack(live.state())[0].id,stack_id);
        let decision=game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        assert!(!decision.offers.iter().any(|offer|matches!(offer.action,Action::Cast{source,..} if source==other_ref)));
        restore_eq(catalog.clone(),&game);
        let mut replay=Game::restore(catalog,initial).unwrap();
        for cmd in tape { replay.submit(&cmd).unwrap(); }
        assert_eq!(snapshot_bytes(&replay),snapshot_bytes(&game));
    }

    #[test]
    fn declared_player_creature_cast_lock_leaves_noncreature_cast_available() {
        use _np_rules_native::game::artifacts::instruction::CastPermissionGrant;
        let mut lock=base_card(uuid(6764),"Creature cast lock fixture",vec![CardType::Instant]);
        lock.abilities.push(spell_ab(&format!("{}:spell:front",lock.id),vec![TargetRequirement::Player],
            vec![Operation::GrantCastPermission { grant: CastPermissionGrant::ProhibitTargetPlayerSpellsThisTurn {
                creature_only:true
            } }]));
        let creature=creature_def(6765,"Creature fixture",2,2);
        let mut other=base_card(uuid(6766),"Other spell fixture",vec![CardType::Instant]);
        other.abilities.push(spell_ab(&format!("{}:spell:front",other.id),vec![],vec![Operation::GainLife {amount:1}]));
        let mountain = mountain(6767);
        let catalog=build_v6_catalog(&[lock.clone(),creature.clone(),other.clone(),mountain.clone()]);
        let mut game=start_game(catalog.clone(),"targeted-creature-cast-lock",vec![
            fc(&lock,A,Zone::Hand),fc(&creature,A,Zone::Hand),fc(&other,A,Zone::Hand),
            fc(&mountain,A,Zone::Battlefield),
        ]);
        let initial=game.snapshot();
        let mut tape=Vec::new();
        tap_all_mountains(&mut game, &mut tape, &mountain.id, A);
        let lock_ref=source(&game,&lock.id);
        let creature_ref=source(&game,&creature.id);
        let other_ref=source(&game,&other.id);
        let selectable=|game:&Game,expected| game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers.iter()
            .any(|offer|matches!(offer.action,Action::Cast{source,..} if source==expected));
        assert!(selectable(&game,creature_ref));
        let reply=command(&game,A,|action|matches!(action,Action::Cast{source,..} if *source==lock_ref),
            vec![choose("target_0",ChoiceValue::Target{target:Target::Player{seat:A}})]);
        apply(&mut game,&mut tape,reply);
        pass(&mut game,&mut tape,A);
        pass(&mut game,&mut tape,B);
        assert_eq!(game.snapshot().state().player(A).unwrap().mana[ManaColor::Red.index()], 1);
        assert!(!selectable(&game,creature_ref));
        assert!(selectable(&game,other_ref));
        restore_eq(catalog.clone(),&game);
        let mut replay=Game::restore(catalog,initial).unwrap();
        for cmd in tape { replay.submit(&cmd).unwrap(); }
        assert_eq!(snapshot_bytes(&replay),snapshot_bytes(&game));
    }

    fn snapshot_bytes(game: &Game) -> Vec<u8> {
        serde_json::to_vec(&game.snapshot()).unwrap()
    }

    fn restore_eq(catalog: Arc<Catalog>, game: &Game) {
        let snap: Snapshot = serde_json::from_slice(&snapshot_bytes(game)).unwrap();
        let restored = Game::restore(catalog, snap).unwrap();
        assert_eq!(snapshot_bytes(&restored), snapshot_bytes(game));
    }

    #[test]
    fn creature_set_goad_resolves_after_priority_and_replays() {
        use _np_rules_native::game::artifacts::instruction::GoadCreatureScope;
        let mut spell = base_card(uuid(410), "Challenge", vec![CardType::Sorcery]);
        spell.abilities.push(spell_ab(
            &format!("{}:spell:front", spell.id), vec![],
            vec![Operation::GoadCreatures { scope: GoadCreatureScope::Opponents }],
        ));
        let ally = creature_def(411, "Ally", 2, 2);
        let first = creature_def(412, "First", 2, 2);
        let second = creature_def(413, "Second", 2, 2);
        let catalog = build_v6_catalog(&[spell.clone(), ally.clone(), first.clone(), second.clone()]);
        let mut game = start_game(catalog.clone(), "creature-set-goad", vec![
            fc(&spell, A, Zone::Hand), fc(&ally, A, Zone::Battlefield),
            fc(&first, B, Zone::Battlefield), fc(&second, B, Zone::Battlefield),
        ]);
        let initial = game.snapshot();
        let own = source(&game, &ally.id);
        let affected = [source(&game, &first.id), source(&game, &second.id)];
        let spell_ref = source(&game, &spell.id);
        let mut tape = Vec::new();
        let cast = command(&game, A, |a| matches!(a, Action::Cast { source, .. } if *source == spell_ref), vec![]);
        apply(&mut game, &mut tape, cast);
        pass(&mut game, &mut tape, A);
        assert!(!game.snapshot().state().is_goaded(affected[0]));
        restore_eq(catalog.clone(), &game);
        pass(&mut game, &mut tape, B);
        let resolved = game.snapshot();
        assert!(!resolved.state().is_goaded(own));
        for object in affected {
            assert!(resolved.state().is_goaded_by(object, A));
            assert_eq!(resolved.state().goad_designation_count(object), 1);
        }
        restore_eq(catalog.clone(), &game);
        let mut replay = Game::restore(catalog, initial).unwrap();
        for cmd in tape { replay.submit(&cmd).unwrap(); }
        assert_eq!(snapshot_bytes(&replay), snapshot_bytes(&game));
    }

    #[test]
    fn v6_flashback_casts_from_graveyard_exiles_and_replays() {
        let mtn = mountain(1);
        let mut bolt = base_card(uuid(2), "Flashback Bolt", vec![CardType::Instant]);
        bolt.colors = vec![ManaColor::Red];
        bolt.color_identity = vec![ManaColor::Red];
        bolt.mana_cost = Some(mana(1, Some((ManaColor::Red, 1))));
        bolt.abilities = vec![
            spell_ab(
                &format!("{}:spell:front", bolt.id),
                vec![TargetRequirement::AnyTarget],
                vec![Operation::Damage {
                    amount: 3,
                    target: 0,
                }],
            ),
            perm_ab(
                &format!("{}:perm:flashback", bolt.id),
                CastPermission::Flashback {
                    mana: mana(0, Some((ManaColor::Red, 1))),
                    life_payment: 0,
                },
            ),
        ];
        let catalog = build_v6_catalog(&[mtn.clone(), bolt.clone()]);
        let initial_cards = vec![fc(&bolt, A, Zone::Graveyard), fc(&mtn, A, Zone::Battlefield)];
        let mut game = start_game(catalog.clone(), "v6-flashback", initial_cards);
        let initial = game.snapshot();
        let mut tape = Vec::new();
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        tap_all_mountains(&mut game, &mut tape, &mtn.id, A);
        let spell = source(&game, &bolt.id);
        let cast_cmd = command_route(
            &game,
            A,
            OfferedCastRoute::Flashback,
            spell,
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Player { seat: B },
                },
            )],
        );
        apply(&mut game, &mut tape, cast_cmd);
        let held = game.snapshot();
        assert_eq!(
            stack(held.state())[0]
                .paid_cost
                .as_ref()
                .unwrap()
                .declaration
                .cast_method,
            CastMethod::Flashback
        );
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        assert_eq!(game.snapshot().state().player(B).unwrap().life, 37);
        assert_eq!(
            game.snapshot().state().card(spell.id).unwrap().zone,
            Zone::Exile
        );
        restore_eq(catalog.clone(), &game);
        let mut replay = Game::restore(catalog, initial).unwrap();
        for cmd in tape {
            replay.submit(&cmd).unwrap();
        }
        assert_eq!(snapshot_bytes(&replay), snapshot_bytes(&game));
    }

    #[test]
    fn v6_overload_casts_without_targets_and_rejects_target_slot() {
        let mtn = mountain(10);
        let bear = creature_def(11, "Bear", 2, 2);
        let mut sweep = base_card(uuid(12), "Overload Sweep", vec![CardType::Sorcery]);
        sweep.colors = vec![ManaColor::Red];
        sweep.color_identity = vec![ManaColor::Red];
        sweep.mana_cost = Some(mana(1, Some((ManaColor::Red, 1))));
        sweep.abilities = vec![
            spell_ab(
                &format!("{}:spell:front", sweep.id),
                vec![TargetRequirement::Creature],
                vec![Operation::Damage {
                    amount: 2,
                    target: 0,
                }],
            ),
            AbilityDefinition {
                id: format!("{}:overload:front", sweep.id),
                kind: AbilityKind::OverloadedSpell {
                    mana: mana(1, Some((ManaColor::Red, 2))),
                },
                targets: Vec::new(),
                instructions: vec![Operation::DamageBatch {
                    batch: DamageBatch {
                        amount: AmountExpr::Fixed(2),
                        recipients: vec![RecipientRef::Battlefield {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::Opponent,
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                        }],
                    },
                }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        let catalog = build_v6_catalog(&[mtn.clone(), bear.clone(), sweep.clone()]);
        let mut game = start_game(
            catalog.clone(),
            "v6-overload",
            vec![
                fc(&sweep, A, Zone::Hand),
                fc(&bear, A, Zone::Battlefield),
                fc(&bear, B, Zone::Battlefield),
                fc(&bear, B, Zone::Battlefield),
                fc(&mtn, A, Zone::Battlefield),
                fc(&mtn, A, Zone::Battlefield),
                fc(&mtn, A, Zone::Battlefield),
            ],
        );
        let mut tape = Vec::new();
        tap_all_mountains(&mut game, &mut tape, &mtn.id, A);
        let spell = source(&game, &sweep.id);
        let b_bear = game
            .snapshot()
            .state()
            .cards()
            .find(|c| c.definition == bear.id && c.controller == B)
            .unwrap()
            .reference();
        let bad = command_route(
            &game,
            A,
            OfferedCastRoute::Overload,
            spell,
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Object { object: b_bear },
                },
            )],
        );
        let before = snapshot_bytes(&game);
        assert_eq!(
            game.submit(&bad).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(snapshot_bytes(&game), before);

        let legal = command_route(&game, A, OfferedCastRoute::Overload, spell, vec![]);
        apply(&mut game, &mut tape, legal);
        assert_eq!(
            stack(game.snapshot().state())[0]
                .paid_cost
                .as_ref()
                .unwrap()
                .declaration
                .cast_method,
            CastMethod::Overload
        );
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        let surviving_b = game
            .snapshot()
            .state()
            .cards()
            .filter(|c| c.definition == bear.id && c.controller == B && c.zone == Zone::Battlefield)
            .count();
        assert_eq!(surviving_b, 0);
        let surviving_a = game
            .snapshot()
            .state()
            .cards()
            .filter(|c| c.definition == bear.id && c.controller == A && c.zone == Zone::Battlefield)
            .count();
        assert_eq!(surviving_a, 1);
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_spectacle_offered_only_after_opponent_lost_life() {
        let mtn = mountain(20);
        let mut ping = base_card(uuid(21), "Ping", vec![CardType::Instant]);
        ping.colors = vec![ManaColor::Red];
        ping.color_identity = vec![ManaColor::Red];
        ping.mana_cost = Some(mana(0, Some((ManaColor::Red, 1))));
        ping.abilities.push(spell_ab(
            &format!("{}:spell:front", ping.id),
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Damage {
                amount: 1,
                target: 0,
            }],
        ));
        let mut spec = base_card(uuid(22), "Spectacle Blast", vec![CardType::Sorcery]);
        spec.colors = vec![ManaColor::Red];
        spec.color_identity = vec![ManaColor::Red];
        spec.mana_cost = Some(mana(2, Some((ManaColor::Red, 1))));
        spec.abilities = vec![
            spell_ab(
                &format!("{}:spell:front", spec.id),
                vec![TargetRequirement::AnyTarget],
                vec![Operation::Damage {
                    amount: 3,
                    target: 0,
                }],
            ),
            perm_ab(
                &format!("{}:perm:spectacle", spec.id),
                CastPermission::Spectacle {
                    mana: mana(0, Some((ManaColor::Red, 1))),
                },
            ),
        ];
        let catalog = build_v6_catalog(&[mtn.clone(), ping.clone(), spec.clone()]);
        let mut game = start_game(
            catalog.clone(),
            "v6-spectacle",
            vec![
                fc(&ping, A, Zone::Hand),
                fc(&spec, A, Zone::Hand),
                fc(&mtn, A, Zone::Battlefield),
                fc(&mtn, A, Zone::Battlefield),
            ],
        );
        let mut tape = Vec::new();
        let spec_ref = source(&game, &spec.id);
        let has_spectacle = |game: &Game| {
            game.observe(Viewer::Seat(A))
                .unwrap()
                .decision
                .unwrap()
                .offers
                .iter()
                .any(|o| {
                    matches!(o.action, Action::Cast { source, .. } if source == spec_ref)
                        && offered_cast_route(o) == Some(OfferedCastRoute::Spectacle)
                })
        };
        assert!(!has_spectacle(&game));

        let ping_ref = source(&game, &ping.id);
        let cast_ping = command_route(
            &game,
            A,
            OfferedCastRoute::Printed,
            ping_ref,
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Player { seat: B },
                },
            )],
        );
        apply(&mut game, &mut tape, cast_ping);
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        assert_eq!(game.snapshot().state().player(B).unwrap().life, 39);
        assert!(has_spectacle(&game));

        let cast_spec = command_route(
            &game,
            A,
            OfferedCastRoute::Spectacle,
            spec_ref,
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Player { seat: B },
                },
            )],
        );
        apply(&mut game, &mut tape, cast_spec);
        assert_eq!(
            stack(game.snapshot().state())[0]
                .paid_cost
                .as_ref()
                .unwrap()
                .declaration
                .cast_method,
            CastMethod::Spectacle
        );
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        assert_eq!(game.snapshot().state().player(B).unwrap().life, 36);
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_escape_and_fail_closed_alternate_cast_permissions_do_not_bypass_gates() {
        let mut cards = Vec::new();
        let mtn = mountain(30);
        cards.push(mtn.clone());
        let perms = [
            (
                31,
                "Escape Witness",
                CastPermission::Escape {
                    mana: mana(1, Some((ManaColor::Red, 1))),
                    exile_other_count: 2,
                },
            ),
            (
                32,
                "Evoke Witness",
                CastPermission::Evoke {
                    mana: mana(0, Some((ManaColor::Red, 1))),
                    extended_mana: None,
                },
            ),
            (
                33,
                "Bestow Witness",
                CastPermission::Bestow {
                    mana: mana(2, Some((ManaColor::Red, 1))),
                },
            ),
            (
                34,
                "Madness Witness",
                CastPermission::Madness {
                    mana: mana(0, Some((ManaColor::Red, 1))),
                },
            ),
            (
                35,
                "Foretell Witness",
                CastPermission::Foretell {
                    mana: mana(1, None),
                },
            ),
            (
                36,
                "Plot Witness",
                CastPermission::Plot {
                    mana: mana(1, None),
                },
            ),
            (
                37,
                "Warp Witness",
                CastPermission::Warp {
                    mana: mana(0, Some((ManaColor::Red, 1))),
                },
            ),
            (38, "Convoke Witness", CastPermission::Convoke),
            (39, "Delve Witness", CastPermission::Delve),
            (40, "Improvise Witness", CastPermission::Improvise),
        ];
        for (n, name, perm) in perms {
            let mut c = base_card(uuid(n), name, vec![CardType::Creature]);
            c.colors = vec![ManaColor::Red];
            c.color_identity = vec![ManaColor::Red];
            c.power = Some(2);
            c.toughness = Some(2);
            c.mana_cost = Some(mana(3, Some((ManaColor::Red, 1))));
            c.abilities = vec![
                spell_ab(&format!("{}:spell:front", c.id), vec![], vec![]),
                perm_ab(&format!("{}:perm:0", c.id), perm),
            ];
            cards.push(c);
        }
        let catalog = build_v6_catalog(&cards);
        let mut fixture_cards = vec![fc(&mtn, A, Zone::Battlefield), fc(&mtn, A, Zone::Battlefield)];
        fixture_cards.push(fc(&cards[1], A, Zone::Graveyard)); // Escape with 0 other GY cards
        for c in &cards[2..=7] {
            fixture_cards.push(fc(c, A, Zone::Hand));
        }
        let game = start_game(catalog, "v6-fail-closed-perms", fixture_cards);
        let offers = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers;
        let forbidden = [
            OfferedCastRoute::Escape,
            OfferedCastRoute::Evoke,
            OfferedCastRoute::Bestow,
            OfferedCastRoute::Madness,
            OfferedCastRoute::Foretell,
            OfferedCastRoute::Plot,
            OfferedCastRoute::Warp,
        ];
        for offer in &offers {
            if let Some(route) = offered_cast_route(offer) {
                assert!(
                    !forbidden.contains(&route),
                    "fail-closed route {route:?} must not be offered"
                );
            }
        }
        // Escape permission with exile_other_count == 0 must fail validation.
        let bad_escape = CastPermission::Escape {
            mana: mana(1, None),
            exile_other_count: 0,
        };
        assert!(bad_escape.validate().is_err());
    }

    #[test]
    fn v6_loyalty_once_per_turn_and_crew_power_enforced() {
        use _np_rules_native::game::events::{Cardinality, SourceRoster, SubjectRelation,
            Subscription, TapManaScope, Timing};
        use _np_rules_native::game::artifacts::{ObjectPredicate, TriggerEvent};
        let mut bear = creature_def(50, "Bear", 2, 2);
        let mut contributor = spell_ab(&format!("{}:power-cost-contributor", bear.id), vec![],
            vec![Operation::ModifyBoundPowerCostPermanent { modifier: Modifier {
                granted_abilities: vec![], power: 0, toughness: 0,
                keywords: vec![_np_rules_native::game::artifacts::Keyword::Trample],
                remove_keywords: vec![], protection: vec![],
            }}]);
        contributor.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Tap {
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                becomes_tapped: true,
                mana_scope: TapManaScope::CrewPayment,
            },
            cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
        }) };
        bear.abilities.push(contributor);
        let elf = creature_def(51, "Elf", 1, 1);
        let mut pw = base_card(uuid(52), "Test Planeswalker", vec![CardType::Planeswalker]);
        pw.legendary = true;
        pw.mana_cost = Some(zero_mana());
        pw.abilities = vec![
            spell_ab(&format!("{}:spell:front", pw.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:entry:loyalty", pw.id),
                kind: AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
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
                id: format!("{}:loyalty:0", pw.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: zero_mana(),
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
                        requirements: ActivationRequirements {
                            source_counter: Some(SourceCounterCost {
                                counter: CounterKind::Loyalty,
                                amount: 1,
                                any_kind: false,
                            }),
                            ..ActivationRequirements::default()
                        },
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::GainLife { amount: 2 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        let mut vehicle = base_card(uuid(53), "Test Vehicle", vec![CardType::Artifact]);
        vehicle.subtypes = vec!["vehicle".into()];
        vehicle.mana_cost = Some(mana(2, None));
        vehicle.abilities = vec![
            spell_ab(&format!("{}:spell:front", vehicle.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:crew:0", vehicle.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: Some(3),
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::ModifySource {
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: vec![_np_rules_native::game::artifacts::Keyword::Haste],
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        let catalog = build_v6_catalog(&[bear.clone(), elf.clone(), pw.clone(), vehicle.clone()]);
        let mut game = start_game(
            catalog.clone(),
            "v6-loyalty-crew",
            vec![
                fc(&pw, A, Zone::Hand),
                fc(&vehicle, A, Zone::Battlefield),
                fc(&bear, A, Zone::Battlefield),
                fc(&elf, A, Zone::Battlefield),
            ],
        );
        let mut tape = Vec::new();
        let pw_hand = source(&game, &pw.id);
        let cast_pw = command(
            &game,
            A,
            |a| matches!(a, Action::Cast { source, .. } if *source == pw_hand),
            vec![],
        );
        apply(&mut game, &mut tape, cast_pw);
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        let pw_ref = source(&game, &pw.id);
        assert_eq!(
            game.snapshot()
                .state()
                .object(pw_ref)
                .unwrap()
                .counters
                .get("loyalty"),
            Some(&3)
        );
        let veh_ref = source(&game, &vehicle.id);
        let bear_ref = source(&game, &bear.id);
        let elf_ref = source(&game, &elf.id);

        // Activate loyalty once: succeeds and blocks second activation same turn.
        let loyalty_cmd = command(
            &game,
            A,
            |a| matches!(a, Action::Activate { source, .. } if *source == pw_ref),
            vec![],
        );
        apply(&mut game, &mut tape, loyalty_cmd);
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        assert_eq!(game.snapshot().state().player(A).unwrap().life, 42);
        let offers = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers;
        assert!(!offers.iter().any(
            |o| matches!(o.action, Action::Activate { source, .. } if source == pw_ref)
        ));

        // Crew rejects insufficient power (2 < 3) and accepts bear + elf (2 + 1 == 3).
        let bad_crew = command(
            &game,
            A,
            |a| matches!(a, Action::Activate { source, .. } if *source == veh_ref),
            vec![choose(
                "crew_tap",
                ChoiceValue::CostObject { object: bear_ref },
            )],
        );
        let before = snapshot_bytes(&game);
        assert_eq!(
            game.submit(&bad_crew).unwrap_err().code,
            ErrorCode::IllegalAction
        );
        assert_eq!(snapshot_bytes(&game), before);

        let good_crew = command(
            &game,
            A,
            |a| matches!(a, Action::Activate { source, .. } if *source == veh_ref),
            vec![ChoiceInput {
                slot: "crew_tap".into(),
                values: vec![
                    ChoiceValue::CostObject { object: bear_ref },
                    ChoiceValue::CostObject { object: elf_ref },
                ],
            }],
        );
        apply(&mut game, &mut tape, good_crew);
        assert!(game.snapshot().state().object(bear_ref).unwrap().tapped);
        assert!(game.snapshot().state().object(elf_ref).unwrap().tapped);
        let before = game.observe(Viewer::Spectator).unwrap();
        assert_eq!(before.stack.len(), 2);
        assert_eq!(before.stack[1].source, Some(bear_ref));
        restore_eq(catalog.clone(), &game);
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        let after = game.observe(Viewer::Spectator).unwrap();
        assert_eq!(after.stack.len(), 1, "the crew activation is still waiting");
        let trample = _np_rules_native::game::artifacts::Keyword::Trample;
        assert!(after.visible_card(veh_ref).unwrap().keywords.contains(&trample));
        assert!(!after.visible_card(bear_ref).unwrap().keywords.contains(&trample));
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_life_payment_and_price_options_enforce_choice_and_emit_event() {
        let mut artifact = base_card(uuid(60), "Price Artifact", vec![CardType::Artifact]);
        artifact.mana_cost = Some(mana(1, None));
        artifact.abilities = vec![
            spell_ab(&format!("{}:spell:front", artifact.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:ab:life", artifact.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 2,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::GainLife { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{}:ab:options", artifact.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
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
                        requirements: ActivationRequirements {
                            limit: Some(ActivationUseLimit::OncePerTurn),
                            price_options: vec![
                                ActivationPriceOption {
                                    id: PriceOptionId(0),
                                    mana: mana(2, None),
                                    life: 0,
                                    snow: 0,
                                },
                                ActivationPriceOption {
                                    id: PriceOptionId(1),
                                    mana: zero_mana(),
                                    life: 3,
                                    snow: 0,
                                },
                            ],
                            ..ActivationRequirements::default()
                        },
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::GainLife { amount: 4 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        let catalog = build_v6_catalog(&[artifact.clone()]);
        let mut game = start_game(
            catalog.clone(),
            "v6-life-price-options",
            vec![fc(&artifact, A, Zone::Battlefield)],
        );
        let mut tape = Vec::new();
        let src = source(&game, &artifact.id);
        let life_cmd = command(
            &game,
            A,
            |a| matches!(a, Action::Activate { source, ability } if *source == src && ability.ends_with(":ab:life")),
            vec![],
        );
        let evs = apply(&mut game, &mut tape, life_cmd);
        assert!(evs.iter().any(|e| matches!(e, EventKind::ActivationLifePaid { seat: A, amount: 2, .. })));
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        assert_eq!(game.snapshot().state().player(A).unwrap().life, 39);

        // With 0 mana, selecting price_0 ({2}) fails; selecting price_1 (pay 3 life) succeeds.
        let bad_price = command(
            &game,
            A,
            |a| matches!(a, Action::Activate { source, ability } if *source == src && ability.ends_with(":ab:options")),
            vec![choose(
                "price_option",
                ChoiceValue::Option {
                    id: "price_0".into(),
                },
            )],
        );
        let before = snapshot_bytes(&game);
        assert_eq!(
            game.submit(&bad_price).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(snapshot_bytes(&game), before);

        let good_price = command(
            &game,
            A,
            |a| matches!(a, Action::Activate { source, ability } if *source == src && ability.ends_with(":ab:options")),
            vec![choose(
                "price_option",
                ChoiceValue::Option {
                    id: "price_1".into(),
                },
            )],
        );
        let evs = apply(&mut game, &mut tape, good_price);
        assert!(evs.iter().any(|e| matches!(e, EventKind::ActivationLifePaid { seat: A, amount: 3, .. })));
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        assert_eq!(game.snapshot().state().player(A).unwrap().life, 40);
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_mode_count_two_and_target_groups_split_distinct_controllers_up_to() {
        let mut modal = base_card(uuid(70), "Choose Two", vec![CardType::Sorcery]);
        modal.mana_cost = Some(zero_mana());
        modal.abilities.push(AbilityDefinition {
            id: format!("{}:spell:front", modal.id),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: vec![
                ModeDefinition {
                    id: ModeId(0),
                    targets: Vec::new(),
                    instructions: vec![Operation::GainLife { amount: 2 }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
                ModeDefinition {
                    id: ModeId(1),
                    targets: vec![TargetRequirement::AnyTarget],
                    instructions: vec![Operation::Damage {
                        amount: 3,
                        target: 0,
                    }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
                ModeDefinition {
                    id: ModeId(2),
                    targets: Vec::new(),
                    instructions: vec![Operation::GainLife { amount: 5 }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
            ],
            mode_count: Some(2),
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let mut split = base_card(uuid(71), "Split Three", vec![CardType::Sorcery]);
        split.mana_cost = Some(zero_mana());
        split.abilities.push(AbilityDefinition {
            id: format!("{}:spell:front", split.id),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::AllocatedDamage {
                allocation: AllocatedDamage::Split {
                    group: TargetGroupId(0),
                    total: 3,
                },
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![TargetGroup {
                id: TargetGroupId(0),
                requirement: TargetRequirement::AnyTarget,
                count: TargetCount::Range {
                    minimum: 1,
                    maximum: 3,
                },
                division: Some(3),
                division_spec: None,
                distinct_controllers: false,
                same_owner: false,
                globally_distinct: false,
                different_from_groups: Vec::new(),
                same_player_group: None,
                shared_permanent_type_group: None,
                activation_opponent_comparison: None,
            }],
        });
        let catalog = build_v6_catalog(&[modal.clone(), split.clone()]);
        let mut game = start_game(
            catalog.clone(),
            "v6-modal-split",
            vec![fc(&modal, A, Zone::Hand), fc(&split, A, Zone::Hand)],
        );
        let mut tape = Vec::new();
        let modal_ref = source(&game, &modal.id);
        let one_mode = command(
            &game,
            A,
            |a| matches!(a, Action::Cast { source, .. } if *source == modal_ref),
            vec![choose(
                "mode",
                ChoiceValue::Option {
                    id: "mode_0".into(),
                },
            )],
        );
        let before = snapshot_bytes(&game);
        assert_eq!(
            game.submit(&one_mode).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(snapshot_bytes(&game), before);

        let two_modes = command(
            &game,
            A,
            |a| matches!(a, Action::Cast { source, .. } if *source == modal_ref),
            vec![
                ChoiceInput {
                    slot: "mode".into(),
                    values: vec![
                        ChoiceValue::Option {
                            id: "mode_0".into(),
                        },
                        ChoiceValue::Option {
                            id: "mode_2".into(),
                        },
                    ],
                },
            ],
        );
        apply(&mut game, &mut tape, two_modes);
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        assert_eq!(game.snapshot().state().player(A).unwrap().life, 47);

        let split_ref = source(&game, &split.id);
        let split_cmd = command(
            &game,
            A,
            |a| matches!(a, Action::Cast { source, .. } if *source == split_ref),
            vec![
                ChoiceInput {
                    slot: "target_group_0".into(),
                    values: vec![
                        ChoiceValue::Target {
                            target: Target::Player { seat: A },
                        },
                        ChoiceValue::Target {
                            target: Target::Player { seat: B },
                        },
                    ],
                },
                choose("share_0_0", ChoiceValue::Number { value: 1 }),
                choose("share_0_1", ChoiceValue::Number { value: 2 }),
            ],
        );
        apply(&mut game, &mut tape, split_cmd);
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        assert_eq!(game.snapshot().state().player(A).unwrap().life, 46);
        assert_eq!(game.snapshot().state().player(B).unwrap().life, 38);
        assert!(journal(game.snapshot().state()).iter().any(|e| matches!(e.kind, EventKind::Damage { dealt: 2, .. })));
        restore_eq(catalog, &game);

        // Contract checks for distinct_controllers and up_to TargetGroup shapes.
        let mut distinct = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Creature,
            TargetCount::Fixed(2),
        );
        distinct.distinct_controllers = true;
        assert!(distinct.validate().is_ok());
        distinct.division = Some(2);
        assert!(distinct.validate().is_err());

        let up_to_group = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Creature,
            TargetCount::up_to(2),
        );
        assert!(up_to_group.count.is_up_to());
        assert_eq!(up_to_group.count.minimum(), 0);
        assert_eq!(up_to_group.count.fixed_maximum(), Some(2));
        assert!(up_to_group.validate().is_ok());
    }

    #[test]
    fn v6_sweep2_target_group_division_spec_globally_distinct_and_different_from_groups() {
        use _np_rules_native::game::artifacts::action_targets::{
            TargetCount, TargetDivision, TargetDivisionKind, TargetDivisionTotal, TargetGroup,
            TargetGroupId, TargetRequirement,
        };

        let mut divided = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::AnyTarget,
            TargetCount::Range {
                minimum: 1,
                maximum: 3,
            },
        );
        divided.division_spec = Some(TargetDivision::fixed_damage(3));
        divided.globally_distinct = true;
        assert!(divided.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<TargetGroup>(serde_json::to_value(&divided).unwrap()).unwrap(),
            divided
        );

        let mut second = TargetGroup::new(
            TargetGroupId(1),
            TargetRequirement::Creature,
            TargetCount::Fixed(1),
        );
        second.different_from_groups = vec![TargetGroupId(0)];
        assert!(second.validate().is_ok());

        // AnnouncedX division_spec with threshold doubling and counter kind.
        let mut x_div = TargetGroup::new(
            TargetGroupId(2),
            TargetRequirement::Creature,
            TargetCount::up_to(2),
        );
        let div = TargetDivision {
            kind: TargetDivisionKind::Counters,
            total: TargetDivisionTotal::AnnouncedX {
                increment: 0,
                double_from: Some(3),
            },
            min_per_target: 1,
        };
        assert_eq!(div.eval_total(Some(2)).unwrap(), 2);
        assert_eq!(div.eval_total(Some(3)).unwrap(), 6);
        x_div.division_spec = Some(div);
        assert!(x_div.validate().is_ok());

        // Adjacent rejections: legacy division + division_spec, distinct_controllers + division_spec,
        // self-exclusion in different_from_groups, duplicate group ids, and increment+double_from.
        let mut both_div = divided.clone();
        both_div.division = Some(3);
        assert!(both_div.validate().is_err());

        let mut div_distinct_ctrl = divided.clone();
        div_distinct_ctrl.requirement = TargetRequirement::Creature;
        div_distinct_ctrl.distinct_controllers = true;
        assert!(div_distinct_ctrl.validate().is_err());

        let mut self_diff = second.clone();
        self_diff.different_from_groups = vec![TargetGroupId(1)];
        assert!(self_diff.validate().is_err());

        let mut dup_diff = second;
        dup_diff.different_from_groups = vec![TargetGroupId(0), TargetGroupId(0)];
        assert!(dup_diff.validate().is_err());

        let bad_x = TargetDivision {
            kind: TargetDivisionKind::Damage,
            total: TargetDivisionTotal::AnnouncedX {
                increment: 1,
                double_from: Some(3),
            },
            min_per_target: 1,
        };
        assert!(bad_x.validate(TargetCount::Fixed(1)).is_err());
    }

    #[test]
    fn v6_sweep2_alternate_cast_permissions_evoke_bestow_warp_madness_foretell_plot() {
        use _np_rules_native::game::artifacts::CastPermission;

        let one_u = ManaCost {
            generic: 1,
            colored: [0, 1, 0, 0, 0, 0],
        };
        let one_r = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 1, 0, 0],
        };
        let hand_routes = [
            CastPermission::Evoke {
                mana: one_u,
                extended_mana: None,
            },
            CastPermission::Bestow { mana: one_u },
            CastPermission::Warp { mana: one_r },
        ];
        for perm in &hand_routes {
            assert!(perm.requires_v6());
            assert!(perm.is_hand_alternate_route());
            assert!(perm.can_cast_from_zone(Zone::Hand));
            assert!(!perm.can_cast_from_zone(Zone::Exile));
            assert!(perm.validate().is_ok());
            assert_eq!(
                serde_json::from_value::<CastPermission>(serde_json::to_value(perm).unwrap())
                    .unwrap(),
                *perm
            );
        }
        assert!(CastPermission::Warp { mana: one_r }.is_exile_on_resolution_or_leave());
        assert!(
            !CastPermission::Evoke {
                mana: one_u,
                extended_mana: None,
            }
            .is_exile_on_resolution_or_leave()
        );

        let exile_routes = [
            CastPermission::Madness { mana: one_r },
            CastPermission::Foretell { mana: one_u },
            CastPermission::Plot { mana: one_u },
        ];
        for perm in &exile_routes {
            assert!(perm.requires_v6());
            assert!(!perm.is_hand_alternate_route());
            assert!(perm.can_cast_from_zone(Zone::Exile));
            assert!(!perm.can_cast_from_zone(Zone::Hand));
            assert!(perm.validate().is_ok());
            assert_eq!(
                serde_json::from_value::<CastPermission>(serde_json::to_value(perm).unwrap())
                    .unwrap(),
                *perm
            );
        }
    }

    #[test]
    fn v6_convoke_delve_improvise_reject_underpayment_and_pay_legally() {
        use _np_rules_native::game::artifacts::cost::{CostPaymentModifier, CostSpec};

        let mtn = mountain(100);
        let bear = creature_def(101, "Convoke Bear", 2, 2);
        let mut relic = base_card(uuid(102), "Improvise Relic", vec![CardType::Artifact]);
        relic.mana_cost = Some(zero_mana());
        relic
            .abilities
            .push(spell_ab(&format!("{}:spell:front", relic.id), vec![], vec![]));
        let fodder = creature_def(103, "Delve Fodder", 1, 1);

        let make_modifier_spell =
            |n: u32, name: &str, modifier: CostPaymentModifier, life: i32| {
                let mut c = base_card(uuid(n), name, vec![CardType::Sorcery]);
                c.mana_cost = Some(mana(3, None));
                c.abilities.push(AbilityDefinition {
                    id: format!("{}:spell:front", c.id),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: vec![Operation::GainLife { amount: life as u32 }],
                    costs: Some(CostSpec {
                        objects: Vec::new(),
                        x_units: 0,
                        kicker: None,
                        addons: Vec::new(),
                        payment_modifiers: vec![modifier],
                        extended_mana: None,
                        ..Default::default()
                    }),
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                });
                c
            };

        let convoke_spell =
            make_modifier_spell(104, "Convoke Boon", CostPaymentModifier::Convoke, 2);
        let delve_spell = make_modifier_spell(105, "Delve Boon", CostPaymentModifier::Delve, 3);
        let improvise_spell =
            make_modifier_spell(106, "Improvise Boon", CostPaymentModifier::Improvise, 4);

        let catalog = build_v6_catalog(&[
            mtn.clone(),
            bear.clone(),
            relic.clone(),
            fodder.clone(),
            convoke_spell.clone(),
            delve_spell.clone(),
            improvise_spell.clone(),
        ]);

        // Convoke: {3} with 1 Mountain + 2 Bears (discount 2 -> pay {1}).
        {
            let mut game = start_game(
                catalog.clone(),
                "v6-convoke",
                vec![
                    fc(&convoke_spell, A, Zone::Hand),
                    fc(&mtn, A, Zone::Battlefield),
                    fc(&bear, A, Zone::Battlefield),
                    fc(&bear, A, Zone::Battlefield),
                ],
            );
            let mut tape = Vec::new();
            let spell_ref = source(&game, &convoke_spell.id);
            let mtn_ref = source(&game, &mtn.id);
            let bears: Vec<ObjectRef> = game
                .snapshot()
                .state()
                .cards()
                .filter(|c| c.definition == bear.id && c.controller == A)
                .map(|c| c.reference())
                .collect();
            assert_eq!(bears.len(), 2);

            let before = snapshot_bytes(&game);
            for underpaid in [
                Vec::new(),
                vec![choose(
                    "convoke_tap",
                    ChoiceValue::CostObject { object: bears[0] },
                )],
            ] {
                let bad = command(
                    &game,
                    A,
                    |a| matches!(a, Action::Cast { source, .. } if *source == spell_ref),
                    underpaid,
                );
                assert_eq!(
                    game.submit(&bad).unwrap_err().code,
                    ErrorCode::IllegalAction
                );
                assert_eq!(snapshot_bytes(&game), before);
            }

            let legal = command(
                &game,
                A,
                |a| matches!(a, Action::Cast { source, .. } if *source == spell_ref),
                vec![ChoiceInput {
                    slot: "convoke_tap".into(),
                    values: bears
                        .iter()
                        .copied()
                        .map(|object| ChoiceValue::CostObject { object })
                        .collect(),
                }],
            );
            apply(&mut game, &mut tape, legal);
            assert!(game.snapshot().state().object(mtn_ref).unwrap().tapped);
            for b in &bears {
                assert!(game.snapshot().state().object(*b).unwrap().tapped);
            }
            pass(&mut game, &mut tape, A);
            pass(&mut game, &mut tape, B);
            assert_eq!(game.snapshot().state().player(A).unwrap().life, 42);
            restore_eq(catalog.clone(), &game);
        }

        // Delve: {3} with 1 Mountain + 2 graveyard cards (discount 2 -> pay {1}).
        {
            let mut game = start_game(
                catalog.clone(),
                "v6-delve",
                vec![
                    fc(&delve_spell, A, Zone::Hand),
                    fc(&mtn, A, Zone::Battlefield),
                    fc(&fodder, A, Zone::Graveyard),
                    fc(&fodder, A, Zone::Graveyard),
                ],
            );
            let mut tape = Vec::new();
            let spell_ref = source(&game, &delve_spell.id);
            let mtn_ref = source(&game, &mtn.id);
            let gy: Vec<ObjectRef> = game
                .snapshot()
                .state()
                .cards()
                .filter(|c| c.definition == fodder.id && c.owner == A)
                .map(|c| c.reference())
                .collect();
            assert_eq!(gy.len(), 2);

            let before = snapshot_bytes(&game);
            let bad = command(
                &game,
                A,
                |a| matches!(a, Action::Cast { source, .. } if *source == spell_ref),
                vec![choose(
                    "delve_exile",
                    ChoiceValue::CostObject { object: gy[0] },
                )],
            );
            assert_eq!(
                game.submit(&bad).unwrap_err().code,
                ErrorCode::IllegalAction
            );
            assert_eq!(snapshot_bytes(&game), before);

            let legal = command(
                &game,
                A,
                |a| matches!(a, Action::Cast { source, .. } if *source == spell_ref),
                vec![ChoiceInput {
                    slot: "delve_exile".into(),
                    values: gy
                        .iter()
                        .copied()
                        .map(|object| ChoiceValue::CostObject { object })
                        .collect(),
                }],
            );
            apply(&mut game, &mut tape, legal);
            assert!(game.snapshot().state().object(mtn_ref).unwrap().tapped);
            for card in &gy {
                assert_eq!(
                    game.snapshot().state().card(card.id).unwrap().zone,
                    Zone::Exile
                );
            }
            pass(&mut game, &mut tape, A);
            pass(&mut game, &mut tape, B);
            assert_eq!(game.snapshot().state().player(A).unwrap().life, 43);
            restore_eq(catalog.clone(), &game);
        }

        // Improvise: {3} with 1 Mountain + 2 untapped artifacts (discount 2 -> pay {1}).
        {
            let mut game = start_game(
                catalog.clone(),
                "v6-improvise",
                vec![
                    fc(&improvise_spell, A, Zone::Hand),
                    fc(&mtn, A, Zone::Battlefield),
                    fc(&relic, A, Zone::Battlefield),
                    fc(&relic, A, Zone::Battlefield),
                ],
            );
            let mut tape = Vec::new();
            let spell_ref = source(&game, &improvise_spell.id);
            let mtn_ref = source(&game, &mtn.id);
            let relics: Vec<ObjectRef> = game
                .snapshot()
                .state()
                .cards()
                .filter(|c| c.definition == relic.id && c.controller == A)
                .map(|c| c.reference())
                .collect();
            assert_eq!(relics.len(), 2);

            let before = snapshot_bytes(&game);
            let bad = command(
                &game,
                A,
                |a| matches!(a, Action::Cast { source, .. } if *source == spell_ref),
                vec![choose(
                    "improvise_tap",
                    ChoiceValue::CostObject { object: relics[0] },
                )],
            );
            assert_eq!(
                game.submit(&bad).unwrap_err().code,
                ErrorCode::IllegalAction
            );
            assert_eq!(snapshot_bytes(&game), before);

            let legal = command(
                &game,
                A,
                |a| matches!(a, Action::Cast { source, .. } if *source == spell_ref),
                vec![ChoiceInput {
                    slot: "improvise_tap".into(),
                    values: relics
                        .iter()
                        .copied()
                        .map(|object| ChoiceValue::CostObject { object })
                        .collect(),
                }],
            );
            apply(&mut game, &mut tape, legal);
            assert!(game.snapshot().state().object(mtn_ref).unwrap().tapped);
            for r in &relics {
                assert!(game.snapshot().state().object(*r).unwrap().tapped);
            }
            pass(&mut game, &mut tape, A);
            pass(&mut game, &mut tape, B);
            assert_eq!(game.snapshot().state().player(A).unwrap().life, 44);
            restore_eq(catalog, &game);
        }
    }

    #[test]
    fn v6_split_second_blocks_non_mana_casts_and_abilities_but_allows_mana() {
        use _np_rules_native::game::artifacts::Keyword;

        let mtn = mountain(110);
        let mut split_spell = base_card(uuid(111), "Split Second Pulse", vec![CardType::Instant]);
        split_spell.keywords = vec![Keyword::SplitSecond];
        split_spell.mana_cost = Some(zero_mana());
        split_spell.abilities.push(spell_ab(
            &format!("{}:spell:front", split_spell.id),
            vec![],
            vec![Operation::GainLife { amount: 2 }],
        ));

        let mut other_instant = base_card(uuid(112), "Response Instant", vec![CardType::Instant]);
        other_instant.mana_cost = Some(zero_mana());
        other_instant.abilities.push(spell_ab(
            &format!("{}:spell:front", other_instant.id),
            vec![],
            vec![Operation::GainLife { amount: 1 }],
        ));

        let mut non_mana_art = base_card(uuid(113), "Stack Trinket", vec![CardType::Artifact]);
        non_mana_art.mana_cost = Some(zero_mana());
        non_mana_art.abilities = vec![
            spell_ab(&format!("{}:spell:front", non_mana_art.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:ab:stack", non_mana_art.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: true,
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
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::GainLife { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];

        let catalog = build_v6_catalog(&[
            mtn.clone(),
            split_spell.clone(),
            other_instant.clone(),
            non_mana_art.clone(),
        ]);
        let mut game = start_game(
            catalog.clone(),
            "v6-split-second",
            vec![
                fc(&split_spell, A, Zone::Hand),
                fc(&other_instant, B, Zone::Hand),
                fc(&non_mana_art, B, Zone::Battlefield),
                fc(&mtn, B, Zone::Battlefield),
            ],
        );
        let mut tape = Vec::new();
        let split_ref = source(&game, &split_spell.id);
        let mtn_ref = source(&game, &mtn.id);
        let art_ref = source(&game, &non_mana_art.id);

        let cast_split = command(
            &game,
            A,
            |a| matches!(a, Action::Cast { source, .. } if *source == split_ref),
            vec![],
        );
        apply(&mut game, &mut tape, cast_split);
        pass(&mut game, &mut tape, A);

        // Under split second, B cannot cast spells or activate non-mana abilities,
        // but can still activate mana abilities and pass.
        let b_offers = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap().offers;
        assert!(!b_offers.iter().any(|o| matches!(o.action, Action::Cast { .. })));
        assert!(!b_offers.iter().any(
            |o| matches!(o.action, Action::Activate { source, .. } if source == art_ref)
        ));
        assert!(b_offers.iter().any(
            |o| matches!(o.action, Action::Activate { source, .. } if source == mtn_ref)
        ));
        assert!(b_offers.iter().any(|o| o.action == Action::Pass));

        let tap_mtn = command(
            &game,
            B,
            |a| matches!(a, Action::Activate { source, .. } if *source == mtn_ref),
            vec![],
        );
        apply(&mut game, &mut tape, tap_mtn);
        assert_eq!(
            game.snapshot().state().player(B).unwrap().mana,
            [0, 0, 0, 1, 0, 0]
        );

        pass(&mut game, &mut tape, B);
        if !stack(game.snapshot().state()).is_empty() {
            pass(&mut game, &mut tape, A);
        }
        assert!(stack(game.snapshot().state()).is_empty());
        assert_eq!(game.snapshot().state().player(A).unwrap().life, 42);

        // After split second leaves the stack, B's normal offers return.
        pass(&mut game, &mut tape, A);
        let b_after = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap().offers;
        assert!(b_after.iter().any(|o| matches!(o.action, Action::Cast { .. })));
        assert!(b_after.iter().any(
            |o| matches!(o.action, Action::Activate { source, .. } if source == art_ref)
        ));
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_affinity_reduces_generic_cost_by_controlled_matching_permanents() {
        let mtn = mountain(120);
        let mut bauble = base_card(uuid(121), "Affinity Bauble", vec![CardType::Artifact]);
        bauble.mana_cost = Some(zero_mana());
        bauble
            .abilities
            .push(spell_ab(&format!("{}:spell:front", bauble.id), vec![], vec![]));

        let mut frog = creature_def(122, "Affinity Creature", 2, 2);
        frog.mana_cost = Some(mana(4, None));
        frog.abilities.push(perm_ab(
            &format!("{}:perm:affinity", frog.id),
            CastPermission::Affinity {
                quality: "artifacts".into(),
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            },
        ));

        let catalog = build_v6_catalog(&[mtn.clone(), bauble.clone(), frog.clone()]);

        // With 0 artifacts and 1 Mountain, {4} is unpayable.
        let g0 = start_game(
            catalog.clone(),
            "v6-affinity-0",
            vec![fc(&frog, A, Zone::Hand), fc(&mtn, A, Zone::Battlefield)],
        );
        let g0_offers = g0.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers;
        assert!(!g0_offers.iter().any(|o| matches!(o.action, Action::Cast { .. })));

        // With 2 artifacts and 1 Mountain, {4} - {2} = {2} is still unpayable.
        let g2 = start_game(
            catalog.clone(),
            "v6-affinity-2",
            vec![
                fc(&frog, A, Zone::Hand),
                fc(&mtn, A, Zone::Battlefield),
                fc(&bauble, A, Zone::Battlefield),
                fc(&bauble, A, Zone::Battlefield),
            ],
        );
        let g2_offers = g2.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers;
        assert!(!g2_offers.iter().any(|o| matches!(o.action, Action::Cast { .. })));

        // With 3 artifacts and 1 Mountain, {4} - {3} = {1} is payable and resolves.
        let mut g3 = start_game(
            catalog.clone(),
            "v6-affinity-3",
            vec![
                fc(&frog, A, Zone::Hand),
                fc(&mtn, A, Zone::Battlefield),
                fc(&bauble, A, Zone::Battlefield),
                fc(&bauble, A, Zone::Battlefield),
                fc(&bauble, A, Zone::Battlefield),
            ],
        );
        let mut tape = Vec::new();
        let frog_ref = source(&g3, &frog.id);
        let mtn_ref = source(&g3, &mtn.id);
        let cast_frog = command(
            &g3,
            A,
            |a| matches!(a, Action::Cast { source, .. } if *source == frog_ref),
            vec![],
        );
        apply(&mut g3, &mut tape, cast_frog);
        assert!(g3.snapshot().state().object(mtn_ref).unwrap().tapped);
        pass(&mut g3, &mut tape, A);
        pass(&mut g3, &mut tape, B);
        let live_frog = source(&g3, &frog.id);
        assert_eq!(
            g3.snapshot().state().object(live_frog).unwrap().zone,
            Zone::Battlefield
        );
        restore_eq(catalog, &g3);
    }

    #[test]
    fn v6_madness_sorcery_casts_from_exile_under_non_sorcery_timing() {
        let mtn = mountain(130);
        let mut dummy_instant = base_card(uuid(131), "Stack Holder", vec![CardType::Instant]);
        dummy_instant.mana_cost = Some(zero_mana());
        dummy_instant.abilities.push(spell_ab(
            &format!("{}:spell:front", dummy_instant.id),
            vec![],
            vec![Operation::GainLife { amount: 1 }],
        ));

        let discard_op: Operation = serde_json::from_value(json!({
            "op": "select_from_hand",
            "instruction": { "kind": "discard", "count": 1 },
        }))
        .unwrap();
        let mut discard_instant = base_card(uuid(132), "Instant Discard", vec![CardType::Instant]);
        discard_instant.mana_cost = Some(zero_mana());
        discard_instant.abilities.push(spell_ab(
            &format!("{}:spell:front", discard_instant.id),
            vec![],
            vec![discard_op],
        ));

        let mut plain_sorcery = base_card(uuid(133), "Plain Sorcery", vec![CardType::Sorcery]);
        plain_sorcery.mana_cost = Some(zero_mana());
        plain_sorcery.abilities.push(spell_ab(
            &format!("{}:spell:front", plain_sorcery.id),
            vec![],
            vec![Operation::GainLife { amount: 5 }],
        ));

        let madness_cost = mana(0, Some((ManaColor::Red, 1)));
        let mut madness_sorcery = base_card(uuid(134), "Madness Sorcery", vec![CardType::Sorcery]);
        madness_sorcery.colors = vec![ManaColor::Red];
        madness_sorcery.color_identity = vec![ManaColor::Red];
        madness_sorcery.mana_cost = Some(mana(2, Some((ManaColor::Red, 1))));
        madness_sorcery.abilities = vec![
            spell_ab(
                &format!("{}:spell:front", madness_sorcery.id),
                vec![],
                vec![Operation::GainLife { amount: 3 }],
            ),
            AbilityDefinition {
                id: format!("{}:entry:madness", madness_sorcery.id),
                kind: AbilityKind::Entry {
                    rule: EntryRule::MadnessDiscard { mana: madness_cost },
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
            perm_ab(
                &format!("{}:perm:madness", madness_sorcery.id),
                CastPermission::Madness { mana: madness_cost },
            ),
        ];

        let catalog = build_v6_catalog(&[
            mtn.clone(),
            dummy_instant.clone(),
            discard_instant.clone(),
            plain_sorcery.clone(),
            madness_sorcery.clone(),
        ]);
        let mut game = start_game(
            catalog.clone(),
            "v6-madness-non-instant-timing",
            vec![
                fc(&dummy_instant, A, Zone::Hand),
                fc(&discard_instant, A, Zone::Hand),
                fc(&plain_sorcery, A, Zone::Hand),
                fc(&madness_sorcery, A, Zone::Hand),
                fc(&mtn, A, Zone::Battlefield),
                fc(&mtn, A, Zone::Battlefield),
                fc(&mtn, A, Zone::Battlefield),
            ],
        );
        let mut tape = Vec::new();
        let dummy_ref = source(&game, &dummy_instant.id);
        let discard_ref = source(&game, &discard_instant.id);
        let plain_ref = source(&game, &plain_sorcery.id);
        let mad_hand = source(&game, &madness_sorcery.id);

        // Keep dummy_instant on the stack so sorcery_timing() is false.
        let cast_dummy = command(
            &game,
            A,
            |a| matches!(a, Action::Cast { source, .. } if *source == dummy_ref),
            vec![],
        );
        apply(&mut game, &mut tape, cast_dummy);

        let offers_before = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers;
        assert!(!offers_before.iter().any(
            |o| matches!(o.action, Action::Cast { source, .. } if source == plain_ref)
        ));
        assert!(!offers_before.iter().any(
            |o| matches!(o.action, Action::Cast { source, .. } if source == mad_hand)
        ));

        // Resolve discard_instant while dummy_instant stays on the stack.
        let cast_discard = command(
            &game,
            A,
            |a| matches!(a, Action::Cast { source, .. } if *source == discard_ref),
            vec![],
        );
        apply(&mut game, &mut tape, cast_discard);
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);

        let choose_mad = command(
            &game,
            A,
            |a| *a == Action::Choose,
            vec![choose(
                "selection_cards",
                ChoiceValue::Target {
                    target: Target::Object { object: mad_hand },
                },
            )],
        );
        apply(&mut game, &mut tape, choose_mad);

        let mad_exile = source(&game, &madness_sorcery.id);
        assert_eq!(
            game.snapshot().state().card(mad_exile.id).unwrap().zone,
            Zone::Exile
        );
        assert_eq!(stack(game.snapshot().state()).len(), 1);

        // Plain sorcery remains blocked, while Madness sorcery IS castable from exile.
        let offers_after = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers;
        assert!(!offers_after.iter().any(
            |o| matches!(o.action, Action::Cast { source, .. } if source == plain_ref)
        ));
        let cast_mad = command_route(&game, A, OfferedCastRoute::Madness, mad_exile, vec![]);
        apply(&mut game, &mut tape, cast_mad);
        assert_eq!(
            stack(game.snapshot().state())
                .last()
                .unwrap()
                .paid_cost
                .as_ref()
                .unwrap()
                .declaration
                .cast_method,
            CastMethod::Madness
        );

        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        assert_eq!(game.snapshot().state().player(A).unwrap().life, 43);
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        assert_eq!(game.snapshot().state().player(A).unwrap().life, 44);
        assert!(stack(game.snapshot().state()).is_empty());
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_snow_mana_price_option_requires_snow_source_and_spends_it() {
        let ord_mtn = mountain(140);
        let mut snow_mtn = mountain(141);
        snow_mtn.name = "Snow-Covered Mountain".into();
        snow_mtn.snow = true;

        let mut snow_art = base_card(uuid(142), "Snow Conduit", vec![CardType::Artifact]);
        snow_art.mana_cost = Some(zero_mana());
        snow_art.abilities = vec![
            spell_ab(&format!("{}:spell:front", snow_art.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:ab:snow", snow_art.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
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
                        requirements: ActivationRequirements {
                            price_options: vec![ActivationPriceOption {
                                id: PriceOptionId(0),
                                mana: zero_mana(),
                                life: 0,
                                snow: 1,
                            }],
                            ..ActivationRequirements::default()
                        },
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::GainLife { amount: 3 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];

        let catalog = build_v6_catalog(&[ord_mtn.clone(), snow_mtn.clone(), snow_art.clone()]);

        // Only a non-snow Mountain: snow price option is unavailable.
        let g_no_snow = start_game(
            catalog.clone(),
            "v6-snow-unavailable",
            vec![
                fc(&snow_art, A, Zone::Battlefield),
                fc(&ord_mtn, A, Zone::Battlefield),
            ],
        );
        let art_only = source(&g_no_snow, &snow_art.id);
        let no_snow_offers = g_no_snow
            .observe(Viewer::Seat(A))
            .unwrap()
            .decision
            .unwrap()
            .offers;
        assert!(!no_snow_offers.iter().any(
            |o| matches!(o.action, Action::Activate { source, .. } if source == art_only)
        ));

        // With both ordinary and snow Mountains, reject manual ordinary source, accept snow.
        let mut game = start_game(
            catalog.clone(),
            "v6-snow-spend",
            vec![
                fc(&snow_art, A, Zone::Battlefield),
                fc(&ord_mtn, A, Zone::Battlefield),
                fc(&snow_mtn, A, Zone::Battlefield),
            ],
        );
        let mut tape = Vec::new();
        let art_ref = source(&game, &snow_art.id);
        let ord_ref = source(&game, &ord_mtn.id);
        let snow_ref = source(&game, &snow_mtn.id);

        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|o| matches!(o.action, Action::Activate { source, .. } if source == art_ref))
            .unwrap();
        let ord_choice = offer
            .choices
            .iter()
            .find(|s| s.id == "mana_sources")
            .unwrap()
            .options
            .iter()
            .find(|v| matches!(v, ChoiceValue::ManaSourceMode { source, .. } if *source == ord_ref))
            .unwrap()
            .clone();

        let bad_non_snow = command(
            &game,
            A,
            |a| matches!(a, Action::Activate { source, .. } if *source == art_ref),
            vec![
                choose(
                    "price_option",
                    ChoiceValue::Option {
                        id: "price_0".into(),
                    },
                ),
                choose(
                    "payment",
                    ChoiceValue::Option {
                        id: "manual".into(),
                    },
                ),
                choose("mana_sources", ord_choice),
            ],
        );
        let before = snapshot_bytes(&game);
        assert_eq!(
            game.submit(&bad_non_snow).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(snapshot_bytes(&game), before);

        let good_snow = command(
            &game,
            A,
            |a| matches!(a, Action::Activate { source, .. } if *source == art_ref),
            vec![choose(
                "price_option",
                ChoiceValue::Option {
                    id: "price_0".into(),
                },
            )],
        );
        apply(&mut game, &mut tape, good_snow);
        assert!(game.snapshot().state().object(snow_ref).unwrap().tapped);
        assert!(!game.snapshot().state().object(ord_ref).unwrap().tapped);
        assert!(
            journal(game.snapshot().state())
                .iter()
                .any(|e| matches!(e.kind, EventKind::ManaProduced { snow: true, .. }))
        );
        pass(&mut game, &mut tape, A);
        pass(&mut game, &mut tape, B);
        assert_eq!(game.snapshot().state().player(A).unwrap().life, 43);
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_ward_does_not_block_targeting_and_face_down_ward_forms_match_cr() {
        use _np_rules_native::game::actions::{TargetContext, target_is_legal};
        use _np_rules_native::game::artifacts::Keyword;
        use _np_rules_native::game::state::FaceDownForm;

        let mut warded = creature_def(990, "Warded Bear", 2, 2);
        warded.keywords.push(Keyword::Ward);
        let catalog = build_v6_catalog(&[warded.clone()]);
        let game = start_game(catalog.clone(), "v6-ward-target", vec![fc(&warded, B, Zone::Battlefield)]);
        let warded_ref = source(&game, &warded.id);
        let ctx = TargetContext {
            actor: A,
            source: None,
            source_stack: None,
        };
        assert!(
            target_is_legal(
                game.trusted_state(),
                &catalog,
                ctx,
                &TargetRequirement::Creature,
                &Target::Object { object: warded_ref },
            )
            .unwrap()
        );
        assert!(FaceDownForm::Disguise.grants_ward_two());
        assert!(FaceDownForm::Cloak.grants_ward_two());
        assert!(!FaceDownForm::Morph.grants_ward_two());
        assert!(!FaceDownForm::Manifest.grants_ward_two());
        assert!(!FaceDownForm::Megamorph.grants_ward_two());
    }
}
