use super::{
    Action, Catalog, ChoiceInput, ChoiceValue, Command, ErrorCode, EventKind, Game, GameConfig,
    SeatId, Step, Target, Transition, Viewer, Zone, advance_without_optional_combat, cast_named,
    command, decision, packed_game, run, step,
};
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor};
use _np_rules_native::game::layers::current_characteristics;
use _np_rules_native::game::scheduler::{StackKind, stack};
use _np_rules_native::game::state::{AttachmentTarget, ObjectRef};
use std::sync::Arc;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

type FixtureEntry = (&'static str, SeatId, Zone);

fn lands(cards: &mut Vec<FixtureEntry>, name: &'static str, seat: SeatId, count: usize) {
    cards.extend(std::iter::repeat_n((name, seat, Zone::Battlefield), count));
}

fn pin(name: &str) -> &str {
    CARD_PINS
        .iter()
        .find(|(card, _)| *card == name)
        .unwrap_or_else(|| panic!("no pin for {name}"))
        .1
}

fn session(label: &str, mut entries: Vec<FixtureEntry>, first: SeatId) -> (Arc<Catalog>, Game) {
    // Keep both seats alive when the witness passes multiple end steps.
    for player in [A, B] {
        entries.extend(std::iter::repeat_n(("Forest", player, Zone::Library), 3));
    }
    let (catalog, game) = packed_game(
        "NP_NATIVE_GAME_PACK_V6",
        label,
        &entries,
        2,
        first,
        GameConfig::default(),
    );
    assert_eq!(catalog.schema_version(), 6);
    for (name, _, _) in entries {
        assert_eq!(catalog.card(pin(name)).unwrap().name, name);
        assert!(
            game.trusted_state()
                .cards()
                .any(|card| card.definition == pin(name))
        );
    }
    assert_eq!(step(&game), Step::PrecombatMain);
    (catalog, game)
}

fn reference(game: &Game, name: &str) -> ObjectRef {
    let mut matches = game
        .trusted_state()
        .cards()
        .filter(|card| card.definition == pin(name));
    let object = matches
        .next()
        .unwrap_or_else(|| panic!("absent {name}"))
        .reference();
    assert!(matches.next().is_none(), "ambiguous {name}");
    object
}

fn other(seat: SeatId) -> SeatId {
    if seat == A { B } else { A }
}

fn object(target: ObjectRef) -> Target {
    Target::Object { object: target }
}

fn choose(slot: &str, value: ChoiceValue) -> ChoiceInput {
    ChoiceInput {
        slot: slot.into(),
        values: vec![value],
    }
}

fn assert_denied(game: &mut Game, denied: &Command, reason: ErrorCode) {
    let before = game.snapshot();
    assert_eq!(game.submit(denied).unwrap_err().code, reason);
    assert_eq!(game.snapshot(), before);
}

fn restore(game: &Game, catalog: &Arc<Catalog>) -> Game {
    let bytes = serde_json::to_vec(&game.snapshot()).unwrap();
    let restored = Game::restore(catalog.clone(), serde_json::from_slice(&bytes).unwrap()).unwrap();
    assert_eq!(game.snapshot(), restored.snapshot());
    restored
}

fn replay_submit(game: &mut Game, restored: &mut Game, cmd: &Command) -> Transition {
    let live = game.submit(cmd).unwrap();
    let replay = restored.submit(cmd).unwrap();
    assert_eq!(live.revision, replay.revision);
    assert_eq!(live.events, replay.events);
    assert_eq!(game.snapshot(), restored.snapshot());
    live
}

// Only use for a live stack window with no open choice. A last pass may
// resolve the stack item and open a choice or enqueue another ability.
fn resolve(game: &mut Game, catalog: &Arc<Catalog>) -> Transition {
    let id = stack(game.trusted_state()).last().unwrap().id;
    let mut replay = restore(game, catalog);
    let pass = command(game, |action| *action == Action::Pass, vec![]);
    let mut foreign = pass.clone();
    foreign.pilot = other(pass.pilot);
    assert_denied(game, &foreign, ErrorCode::ForeignPilot);
    replay_submit(game, &mut replay, &pass);
    assert_eq!(stack(game.trusted_state()).last().unwrap().id, id);
    assert_denied(game, &pass, ErrorCode::StaleRevision);
    let last = command(game, |action| *action == Action::Pass, vec![]);
    assert_eq!(last.pilot, other(pass.pilot));
    replay_submit(game, &mut replay, &last)
}

fn move_once(
    transition: &Transition,
    from: ObjectRef,
    origin: Zone,
    to: ObjectRef,
    destination: Zone,
) {
    assert_ne!(from, to);
    assert_eq!(from.id, to.id);
    assert_eq!(transition.events.iter().filter(|event| matches!(&event.kind,
        EventKind::ZoneChanged { from: Some(old), origin: start, to: Some(new), destination: end, .. }
            if (*old, *start, *new, *end) == (from, origin, to, destination)
    )).count(), 1);
}

fn move_to_owner_hand_once(
    game: &Game,
    transition: &Transition,
    from: ObjectRef,
    origin: Zone,
    owner: SeatId,
) {
    let arrival = ObjectRef {
        incarnation: from.incarnation.checked_add(1).unwrap(),
        ..from
    };
    let card = game.trusted_state().object(arrival).unwrap();
    assert_eq!((card.zone, card.owner), (Zone::Hand, owner));

    // A public departure is observable. The journal keeps the new hand
    // incarnation private even though the owner can inspect it.
    let moves = transition
        .events
        .iter()
        .filter_map(|event| match &event.kind {
            EventKind::ZoneChanged {
                from: Some(old),
                origin: start,
                to,
                destination,
                ..
            } if *old == from => Some((*start, *to, *destination)),
            _ => None,
        })
        .collect::<Vec<_>>();
    assert_eq!(
        moves,
        vec![(origin, None, Zone::Hand)],
        "departure of {from:?}"
    );

    for viewer in [
        Viewer::Seat(owner),
        Viewer::Seat(other(owner)),
        Viewer::Spectator,
    ] {
        let visible = viewer == Viewer::Seat(owner);
        let view = game.observe(viewer).unwrap();
        assert_eq!(
            view.player(owner)
                .unwrap()
                .hand
                .iter()
                .any(|entry| entry.reference == arrival),
            visible
        );
    }
}

fn assert_no_departure(transition: &Transition, from: ObjectRef) {
    assert!(!transition.events.iter().any(|event| matches!(&event.kind,
        EventKind::ZoneChanged { from: Some(old), .. } if *old == from)));
}

fn paid_cast(game: &mut Game, seat: SeatId, name: &str, target: Option<Target>, mana: u32) {
    let source = reference(game, name);
    cast_named(game, seat, name, target);
    assert_paid(game, seat, name, source, mana);
}

fn assert_paid(game: &Game, seat: SeatId, name: &str, source: ObjectRef, mana: u32) {
    let frame = stack(game.trusted_state()).last().unwrap();
    assert_eq!(frame.object.program.card.as_str(), pin(name));
    let receipt = frame.paid_cost.as_ref().unwrap();
    assert_eq!((receipt.payer, receipt.announced_source), (seat, source));
    assert_eq!(receipt.mana_spent.into_iter().sum::<u32>(), mana);
}

fn assert_has_haste(game: &Game, catalog: &Catalog, arrival: ObjectRef, expected: bool) {
    let facts = current_characteristics(game.trusted_state(), catalog, arrival)
        .unwrap()
        .unwrap();
    assert_eq!(facts.has_keyword(Keyword::Haste), expected);
}

fn enter_step(game: &mut Game, seat: SeatId, wanted: Step) {
    for _ in 0..64 {
        if game.trusted_state().active_player() == seat && step(game) == wanted {
            return;
        }
        assert!(stack(game.trusted_state()).is_empty());
        advance_without_optional_combat(game);
    }
    panic!("never reached {seat:?} {wanted:?}");
}

fn delayed(game: &Game, name: &str, controller: SeatId, reference: ObjectRef) {
    let [trigger] = stack(game.trusted_state()) else {
        panic!("expected one delayed trigger")
    };
    assert_eq!(
        (trigger.object.kind, trigger.object.controller),
        (StackKind::TriggeredAbility, controller)
    );
    assert_eq!(trigger.object.program.card.as_str(), pin(name));
    assert!(trigger.trigger_occurrence.is_some());
    assert!(trigger.object.targets.is_empty());
    assert_eq!(
        game.trusted_state().object(reference).unwrap().zone,
        Zone::Battlefield
    );
}

fn pass_to(game: &mut Game, pilot: SeatId) {
    if game.decision_owner() != Some(pilot) {
        run(game, |action| *action == Action::Pass);
    }
    assert_eq!(game.decision_owner(), Some(pilot));
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn footsteps_rejects_opposing_graveyard_and_sacrifices_only_the_returned_incarnation() {
    for blink in [false, true] {
        let mut entries = vec![
            ("Footsteps of the Goryo", A, Zone::Hand),
            ("Grizzly Bears", A, Zone::Graveyard),
            ("Savannah Lions", B, Zone::Graveyard),
        ];
        lands(&mut entries, "Swamp", A, 3);
        if blink {
            entries.push(("Flicker of Fate", B, Zone::Hand));
            lands(&mut entries, "Plains", B, 2);
        }
        let (catalog, mut game) = session("footsteps-reanimate", entries, A);
        let source = reference(&game, "Footsteps of the Goryo");
        let wrong = reference(&game, "Savannah Lions");
        let corpse = reference(&game, "Grizzly Bears");
        let illegal = command(
            &game,
            |act| matches!(act, Action::Cast { source: card, .. } if *card == source),
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: object(wrong),
                },
            )],
        );
        assert_denied(&mut game, &illegal, ErrorCode::InvalidSelection);
        paid_cast(
            &mut game,
            A,
            "Footsteps of the Goryo",
            Some(object(corpse)),
            3,
        );
        let transition = resolve(&mut game, &catalog);
        let arrival = reference(&game, "Grizzly Bears");
        move_once(
            &transition,
            corpse,
            Zone::Graveyard,
            arrival,
            Zone::Battlefield,
        );
        assert_has_haste(&game, &catalog, arrival, false);
        enter_step(&mut game, A, Step::End);
        delayed(&game, "Footsteps of the Goryo", A, arrival);
        let mut forged = serde_json::to_value(game.snapshot()).unwrap();
        let receipt = &mut forged["state"]["scheduler"]["stack"][0]["trigger_occurrence"];
        assert!(!receipt.is_null());
        *receipt = serde_json::Value::Null;
        assert!(Game::restore(catalog.clone(), serde_json::from_value(forged).unwrap()).is_err());
        if blink {
            pass_to(&mut game, B);
            paid_cast(&mut game, B, "Flicker of Fate", Some(object(arrival)), 2);
            resolve(&mut game, &catalog);
            let replacement = reference(&game, "Grizzly Bears");
            assert_ne!(arrival, replacement);
            assert_eq!(
                game.trusted_state().object(replacement).unwrap().zone,
                Zone::Battlefield
            );
            let transition = resolve(&mut game, &catalog);
            assert_no_departure(&transition, replacement);
            assert_eq!(
                game.trusted_state().object(replacement).unwrap().zone,
                Zone::Battlefield
            );
        } else {
            let transition = resolve(&mut game, &catalog);
            let grave = reference(&game, "Grizzly Bears");
            move_once(
                &transition,
                arrival,
                Zone::Battlefield,
                grave,
                Zone::Graveyard,
            );
        }
        assert!(stack(game.trusted_state()).is_empty());
    }
}

fn top_reanimation(name: &'static str, buyback: bool, change_top: bool) {
    let mana = match (name, buyback) {
        ("Shallow Grave", _) => 2,
        (_, true) => 5,
        _ => 3,
    };
    let mut entries = vec![
        (name, A, Zone::Hand),
        ("Savannah Lions", A, Zone::Graveyard),
        ("Grizzly Bears", A, Zone::Graveyard),
        ("Plains", A, Zone::Graveyard),
        ("Isamaru, Hound of Konda", B, Zone::Graveyard),
    ];
    lands(&mut entries, "Swamp", A, mana as usize);
    if change_top {
        entries.extend([
            ("Runeclaw Bear", A, Zone::Battlefield),
            ("Murder", B, Zone::Hand),
        ]);
        lands(&mut entries, "Swamp", B, 3);
    }
    let (catalog, mut game) = session("top-reanimation", entries, A);
    let source = reference(&game, name);
    let older = reference(&game, "Savannah Lions");
    let initial_top_creature = reference(&game, "Grizzly Bears");
    let land = reference(&game, "Plains");
    let opposing = reference(&game, "Isamaru, Hound of Konda");
    assert_eq!(
        game.trusted_state().objects_in(A, Zone::Graveyard),
        &[older.id, initial_top_creature.id, land.id]
    );
    let price = if buyback {
        vec![choose("buyback", ChoiceValue::Option { id: "pay".into() })]
    } else {
        vec![]
    };
    let cast = command(
        &game,
        |act| matches!(act, Action::Cast { source: card, .. } if *card == source),
        price,
    );
    game.submit(&cast).unwrap();
    assert_paid(&game, A, name, source, mana);
    assert!(
        stack(game.trusted_state())
            .last()
            .unwrap()
            .object
            .targets
            .is_empty()
    );

    let chosen_name = if change_top {
        let prior = reference(&game, "Runeclaw Bear");
        pass_to(&mut game, B);
        paid_cast(&mut game, B, "Murder", Some(object(prior)), 3);
        resolve(&mut game, &catalog);
        "Runeclaw Bear"
    } else {
        "Grizzly Bears"
    };
    let chosen = reference(&game, chosen_name);
    let transition = resolve(&mut game, &catalog);
    let arrival = reference(&game, chosen_name);
    move_once(
        &transition,
        chosen,
        Zone::Graveyard,
        arrival,
        Zone::Battlefield,
    );
    for untouched in [older, land, opposing] {
        assert_eq!(
            game.trusted_state().object(untouched).unwrap().zone,
            Zone::Graveyard
        );
    }
    assert_eq!(
        game.trusted_state().card(source.id).unwrap().zone,
        if buyback { Zone::Hand } else { Zone::Graveyard }
    );
    assert_has_haste(&game, &catalog, arrival, true);
    enter_step(&mut game, A, Step::End);
    delayed(&game, name, A, arrival);
    let transition = resolve(&mut game, &catalog);
    move_once(
        &transition,
        arrival,
        Zone::Battlefield,
        reference(&game, chosen_name),
        Zone::Exile,
    );
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn shallow_grave_reads_the_top_creature_and_exiles_through_the_stack() {
    top_reanimation("Shallow Grave", false, false);
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn corpse_dance_reads_a_fresh_death_and_buyback_returns_only_the_spell() {
    top_reanimation("Corpse Dance", false, true);
    top_reanimation("Corpse Dance", true, true);
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn macabre_mockery_after_end_has_temporary_stats_and_waits_for_the_next_end() {
    let mut entries = vec![
        ("Macabre Mockery", A, Zone::Hand),
        ("Grizzly Bears", B, Zone::Graveyard),
    ];
    lands(&mut entries, "Swamp", A, 3);
    lands(&mut entries, "Mountain", A, 1);
    let (catalog, mut game) = session("late-end-macabre", entries, B);
    let corpse = reference(&game, "Grizzly Bears");
    enter_step(&mut game, B, Step::End);
    pass_to(&mut game, A);
    paid_cast(&mut game, A, "Macabre Mockery", Some(object(corpse)), 4);
    let transition = resolve(&mut game, &catalog);
    let arrival = reference(&game, "Grizzly Bears");
    move_once(
        &transition,
        corpse,
        Zone::Graveyard,
        arrival,
        Zone::Battlefield,
    );
    let facts = current_characteristics(game.trusted_state(), &catalog, arrival)
        .unwrap()
        .unwrap();
    assert_eq!((facts.controller, facts.power), (A, Some(4)));
    assert_has_haste(&game, &catalog, arrival, true);
    assert!(stack(game.trusted_state()).is_empty());
    enter_step(&mut game, A, Step::PrecombatMain);
    let facts = current_characteristics(game.trusted_state(), &catalog, arrival)
        .unwrap()
        .unwrap();
    assert_eq!((facts.controller, facts.power), (A, Some(2)));
    assert_has_haste(&game, &catalog, arrival, false);
    enter_step(&mut game, A, Step::End);
    delayed(&game, "Macabre Mockery", A, arrival);
    let transition = resolve(&mut game, &catalog);
    let grave = reference(&game, "Grizzly Bears");
    move_once(
        &transition,
        arrival,
        Zone::Battlefield,
        grave,
        Zone::Graveyard,
    );
    assert_eq!(game.trusted_state().object(grave).unwrap().owner, B);
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn grave_upheaval_returns_either_graveyard_with_lasting_haste_and_no_delay() {
    for owner in [A, B] {
        let mut entries = vec![
            ("Grave Upheaval", A, Zone::Hand),
            ("Grizzly Bears", owner, Zone::Graveyard),
        ];
        lands(&mut entries, "Swamp", A, 5);
        lands(&mut entries, "Mountain", A, 1);
        let (catalog, mut game) = session("grave-upheaval", entries, A);
        let corpse = reference(&game, "Grizzly Bears");
        paid_cast(&mut game, A, "Grave Upheaval", Some(object(corpse)), 6);
        let transition = resolve(&mut game, &catalog);
        let arrival = reference(&game, "Grizzly Bears");
        move_once(
            &transition,
            corpse,
            Zone::Graveyard,
            arrival,
            Zone::Battlefield,
        );
        assert_eq!(game.trusted_state().object(arrival).unwrap().controller, A);
        enter_step(&mut game, A, Step::End);
        assert!(stack(game.trusted_state()).is_empty());
        enter_step(&mut game, B, Step::End);
        assert!(stack(game.trusted_state()).is_empty());
        assert_has_haste(&game, &catalog, arrival, true);
    }
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn gruesome_encore_leave_replacement_survives_countered_delayed_exile() {
    let mut entries = vec![
        ("Gruesome Encore", A, Zone::Hand),
        ("Grizzly Bears", B, Zone::Graveyard),
        ("Stifle", B, Zone::Hand),
        ("Unsummon", B, Zone::Hand),
    ];
    lands(&mut entries, "Swamp", A, 3);
    lands(&mut entries, "Island", B, 2);
    let (catalog, mut game) = session("encore-countered-delay", entries, A);
    let corpse = reference(&game, "Grizzly Bears");
    paid_cast(&mut game, A, "Gruesome Encore", Some(object(corpse)), 3);
    let transition = resolve(&mut game, &catalog);
    let arrival = reference(&game, "Grizzly Bears");
    move_once(
        &transition,
        corpse,
        Zone::Graveyard,
        arrival,
        Zone::Battlefield,
    );
    assert_eq!(game.trusted_state().object(arrival).unwrap().controller, A);
    assert_has_haste(&game, &catalog, arrival, true);
    enter_step(&mut game, A, Step::End);
    delayed(&game, "Gruesome Encore", A, arrival);
    let trigger = stack(game.trusted_state())[0].id;
    pass_to(&mut game, B);
    let stifle = reference(&game, "Stifle");
    let stifle_command = |game: &Game, target| {
        command(
            game,
            |action| matches!(action, Action::Cast { source, .. } if *source == stifle),
            vec![choose("target_0", ChoiceValue::Target { target })],
        )
    };
    let wrong = stifle_command(&game, object(arrival));
    assert_denied(&mut game, &wrong, ErrorCode::InvalidSelection);
    let valid = stifle_command(&game, Target::Stack { stack: trigger });
    let mut restored = restore(&game, &catalog);
    replay_submit(&mut game, &mut restored, &valid);
    assert_paid(&game, B, "Stifle", stifle, 1);

    let transition = resolve(&mut game, &catalog);
    assert_no_departure(&transition, arrival);
    assert!(transition.events.iter().any(|event| matches!(
        event.kind,
        EventKind::Scheduler(_np_rules_native::game::scheduler::SchedulerEvent::StackCountered {
            stack, ..
        }) if stack == trigger
    )));
    assert!(stack(game.trusted_state()).is_empty());
    pass_to(&mut game, B);
    paid_cast(&mut game, B, "Unsummon", Some(object(arrival)), 1);
    let transition = resolve(&mut game, &catalog);
    move_once(
        &transition,
        arrival,
        Zone::Battlefield,
        reference(&game, "Grizzly Bears"),
        Zone::Exile,
    );
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum AuraReturn {
    Host {
        controller: SeatId,
        tapped: bool,
        counter: bool,
    },
    Hand,
    TokenAndHand,
    None,
    Attached,
    HostAndHand,
}

fn choose_replayed(
    game: &mut Game,
    catalog: &Arc<Catalog>,
    matches: impl Fn(&Action) -> bool,
    inputs: Vec<ChoiceInput>,
) -> Transition {
    let valid = command(game, matches, inputs);
    let mut foreign = valid.clone();
    foreign.pilot = other(valid.pilot);
    assert_denied(game, &foreign, ErrorCode::ForeignPilot);
    assert!(
        game.observe(Viewer::Seat(foreign.pilot))
            .unwrap()
            .decision
            .is_none()
    );
    let mut restored = restore(game, catalog);
    let transition = replay_submit(game, &mut restored, &valid);
    assert_denied(game, &valid, ErrorCode::StaleRevision);
    transition
}

fn aura_case(
    name: &'static str,
    land: &'static str,
    cost: u32,
    host_name: &'static str,
    owner: SeatId,
    flash_reply: bool,
    expected: AuraReturn,
) {
    let mut entries = vec![
        (name, A, Zone::Hand),
        (host_name, owner, Zone::Battlefield),
        ("Murder", B, Zone::Hand),
    ];
    lands(&mut entries, land, A, cost as usize);
    lands(&mut entries, "Swamp", B, 3);
    if expected == AuraReturn::Attached {
        entries.extend([
            ("Savannah Lions", A, Zone::Battlefield),
            ("Isamaru, Hound of Konda", B, Zone::Battlefield),
        ]);
    }
    let (catalog, mut game) = session(
        "aura-death-return",
        entries,
        if flash_reply { B } else { A },
    );
    let host = reference(&game, host_name);
    let source = reference(&game, name);
    if flash_reply {
        paid_cast(&mut game, B, "Murder", Some(object(host)), 3);
        pass_to(&mut game, A);
    }
    paid_cast(&mut game, A, name, Some(object(host)), cost);
    resolve(&mut game, &catalog);
    let aura = reference(&game, name);
    assert_eq!(
        game.trusted_state().object(aura).unwrap().attached_to,
        Some(AttachmentTarget::Object(host))
    );
    if !flash_reply {
        pass_to(&mut game, B);
        paid_cast(&mut game, B, "Murder", Some(object(host)), 3);
    }
    let killed = resolve(&mut game, &catalog);
    let corpse = reference(&game, host_name);
    let grave_aura = reference(&game, name);
    move_once(&killed, host, Zone::Battlefield, corpse, Zone::Graveyard);
    move_once(
        &killed,
        aura,
        Zone::Battlefield,
        grave_aura,
        Zone::Graveyard,
    );

    if expected == AuraReturn::HostAndHand {
        let offered = decision(&game);
        let slot = &offered.offers[0].choices[0];
        assert_eq!(slot.id, "trigger_order");
        assert_eq!((slot.min, slot.max), (2, 2));
        choose_replayed(
            &mut game,
            &catalog,
            |a| *a == Action::Choose,
            vec![ChoiceInput {
                slot: slot.id.clone(),
                values: slot.options.clone(),
            }],
        );
        let frames = stack(game.trusted_state());
        assert_eq!(frames.len(), 2);
        assert!(frames.iter().all(|frame| frame.object.controller == A
            && frame.object.kind == StackKind::TriggeredAbility
            && frame.object.targets.is_empty()));
        let upper = resolve(&mut game, &catalog);
        let lower = resolve(&mut game, &catalog);
        let arrival = reference(&game, host_name);
        let combined = Transition {
            revision: lower.revision,
            events: upper.events.into_iter().chain(lower.events).collect(),
        };
        move_once(
            &combined,
            corpse,
            Zone::Graveyard,
            arrival,
            Zone::Battlefield,
        );
        move_to_owner_hand_once(&game, &combined, grave_aura, Zone::Graveyard, A);
        assert_eq!(game.trusted_state().object(arrival).unwrap().controller, A);
        return;
    }

    // A non-Horror under Endless Evil causes no trigger. A Screams trigger
    // is still put onto the stack even if no host will be legal on resolution.
    if name == "Endless Evil" && expected == AuraReturn::None {
        assert!(stack(game.trusted_state()).is_empty());
        assert_eq!(
            game.trusted_state().object(grave_aura).unwrap().zone,
            Zone::Graveyard
        );
        return;
    }
    let [trigger] = stack(game.trusted_state()) else {
        panic!("expected the live death trigger for {name}")
    };
    assert_eq!(trigger.object.program.card.as_str(), pin(name));
    assert_eq!(
        (trigger.object.source, trigger.object.controller),
        (Some(aura), A)
    );
    assert!(trigger.object.targets.is_empty());
    assert!(trigger.trigger_occurrence.is_some());
    let result = resolve(&mut game, &catalog);

    match expected {
        AuraReturn::Host {
            controller,
            tapped,
            counter,
        } => {
            let arrival = reference(&game, host_name);
            move_once(&result, corpse, Zone::Graveyard, arrival, Zone::Battlefield);
            let card = game.trusted_state().object(arrival).unwrap();
            assert_eq!(
                (card.owner, card.controller, card.tapped),
                (owner, controller, tapped)
            );
            assert_eq!(
                card.counters.get("+1/+1").copied().unwrap_or(0),
                u32::from(counter)
            );
            assert_eq!(reference(&game, name), grave_aura);
            let facts = current_characteristics(game.trusted_state(), &catalog, arrival)
                .unwrap()
                .unwrap();
            assert_eq!(facts.power, Some(if counter { 3 } else { 2 }));
            assert!(!facts.has_keyword(Keyword::Toxic));
            assert!(!facts.has_keyword(Keyword::Deathtouch));
        }
        AuraReturn::Hand | AuraReturn::TokenAndHand => {
            move_to_owner_hand_once(&game, &result, grave_aura, Zone::Graveyard, A);
            assert_eq!(reference(&game, host_name), corpse);
            if expected == AuraReturn::TokenAndHand {
                let mut tokens = game
                    .trusted_state()
                    .battlefield()
                    .filter(|card| card.kind.is_token());
                let token = tokens.next().unwrap();
                assert!(tokens.next().is_none());
                let facts =
                    current_characteristics(game.trusted_state(), &catalog, token.reference())
                        .unwrap()
                        .unwrap();
                assert_eq!(
                    (
                        facts.name.as_str(),
                        facts.controller,
                        facts.power,
                        facts.toughness
                    ),
                    ("Plaguebearer of Nurgle", A, Some(1), Some(3))
                );
                assert_eq!(facts.colors, vec![ManaColor::Black]);
                assert!(
                    facts
                        .subtypes
                        .iter()
                        .any(|kind| kind.eq_ignore_ascii_case("demon"))
                );
            }
        }
        AuraReturn::None => {
            assert_no_departure(&result, grave_aura);
            assert_eq!(reference(&game, name), grave_aura);
        }
        AuraReturn::Attached => {
            assert_no_departure(&result, grave_aura);
            let own = reference(&game, "Savannah Lions");
            let opposing = reference(&game, "Isamaru, Hound of Konda");
            let decision = decision(&game);
            assert_eq!(decision.actor, A);
            let [offer] = decision.offers.as_slice() else {
                panic!("expected one private Aura entry offer")
            };
            assert_eq!(offer.action, Action::Choose);
            let [slot] = offer.choices.as_slice() else {
                panic!("expected one Aura entry recipient")
            };
            assert_eq!((slot.min, slot.max, slot.options.len()), (1, 1, 2));
            let target = |target| ChoiceValue::Target {
                target: object(target),
            };
            assert!(slot.options.contains(&target(own)));
            assert!(slot.options.contains(&target(opposing)));
            for selection in [
                vec![],
                vec![choose(&slot.id, target(host))],
                vec![choose(&slot.id, target(corpse))],
            ] {
                let invalid = command(&game, |a| *a == Action::Choose, selection);
                assert_denied(&mut game, &invalid, ErrorCode::InvalidSelection);
            }
            // Choose the 2/2 so that attaching -1/-1 does not kill the next host.
            let result = choose_replayed(
                &mut game,
                &catalog,
                |a| *a == Action::Choose,
                vec![choose(&slot.id, target(opposing))],
            );
            let arrival = reference(&game, name);
            move_once(
                &result,
                grave_aura,
                Zone::Graveyard,
                arrival,
                Zone::Battlefield,
            );
            assert_eq!(
                game.trusted_state().object(arrival).unwrap().attached_to,
                Some(AttachmentTarget::Object(opposing))
            );
        }
        AuraReturn::HostAndHand => unreachable!(),
    }
    assert!(stack(game.trusted_state()).is_empty());
}

const TO_CONTROLLER: AuraReturn = AuraReturn::Host {
    controller: A,
    tapped: false,
    counter: false,
};
const TO_OWNER_TAPPED: AuraReturn = AuraReturn::Host {
    controller: B,
    tapped: true,
    counter: false,
};

macro_rules! aura_witness {
    ($selector:ident, $name:literal, $land:literal, $cost:literal, $owner:expr, $flash:literal, $expected:expr) => {
        #[test]
        #[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
        fn $selector() {
            aura_case(
                $name,
                $land,
                $cost,
                "Grizzly Bears",
                $owner,
                $flash,
                $expected,
            );
        }
    };
}

aura_witness!(
    unhallowed_pact_returns_the_host_under_the_aura_controller,
    "Unhallowed Pact",
    "Swamp",
    3,
    B,
    false,
    TO_CONTROLLER
);
aura_witness!(
    false_demise_returns_the_host_and_leaves_the_aura_in_the_graveyard,
    "False Demise",
    "Island",
    3,
    B,
    false,
    TO_CONTROLLER
);
aura_witness!(
    shades_form_uses_the_aura_controller_for_the_return,
    "Shade's Form",
    "Swamp",
    3,
    B,
    false,
    TO_CONTROLLER
);
aura_witness!(
    minions_return_cast_in_response_to_lethal_removal,
    "Minion's Return",
    "Swamp",
    3,
    B,
    true,
    TO_CONTROLLER
);
aura_witness!(
    necrogen_communion_does_not_carry_toxic_to_the_new_incarnation,
    "Necrogen Communion",
    "Swamp",
    2,
    A,
    false,
    TO_CONTROLLER
);
aura_witness!(
    fungal_fortitude_cast_in_response_returns_its_host_tapped_under_its_owner,
    "Fungal Fortitude",
    "Swamp",
    2,
    B,
    true,
    TO_OWNER_TAPPED
);
#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn ferocity_of_the_hunt_returns_to_owner_tapped_without_the_aura_bonus() {
    for land in ["Forest", "Swamp"] {
        aura_case("Ferocity of the Hunt", land, 2, "Grizzly Bears", B, true, TO_OWNER_TAPPED);
    }
    for lands_for_a in [vec!["Forest"], vec!["Plains", "Plains"]] {
        let mut entries = vec![
            ("Ferocity of the Hunt", A, Zone::Hand),
            ("Grizzly Bears", B, Zone::Battlefield),
            ("Murder", B, Zone::Hand),
        ];
        entries.extend(lands_for_a.into_iter().map(|land| (land, A, Zone::Battlefield)));
        lands(&mut entries, "Swamp", B, 3);
        let (catalog, mut game) = session("aura-hybrid-underfunded", entries, B);
        let host = reference(&game, "Grizzly Bears");
        let aura = reference(&game, "Ferocity of the Hunt");
        paid_cast(&mut game, B, "Murder", Some(object(host)), 3);
        pass_to(&mut game, A);
        let restored = restore(&game, &catalog);
        for branch in [&game, &restored] {
            assert!(!decision(branch).offers.iter().any(
                |offer| matches!(offer.action, Action::Cast { source, .. } if source == aura)
            ));
        }
    }
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn abduction_returns_to_the_owner_after_control_changes() {
    use _np_rules_native::game::events;

    for remove_aura in [false, true] {
        let removal = if remove_aura { "Disenchant" } else { "Murder" };
        let mut entries = vec![
            ("Abduction", A, Zone::Hand),
            ("Llanowar Elves", B, Zone::Battlefield),
            (removal, B, Zone::Hand),
        ];
        lands(&mut entries, "Island", A, 4);
        lands(&mut entries, if remove_aura { "Plains" } else { "Swamp" }, B, 3);
        let (catalog, mut game) = session("abduction-layer-two", entries, B);
        let elf = reference(&game, "Llanowar Elves");
        run(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == elf));
        enter_step(&mut game, A, Step::PrecombatMain);
        assert!(game.trusted_state().object(elf).unwrap().tapped);
        paid_cast(&mut game, A, "Abduction", Some(object(elf)), 4);
        let entered = resolve(&mut game, &catalog);
        let aura = reference(&game, "Abduction");
        let attach = entered.events.iter().find(|event| matches!(&event.kind,
            EventKind::AttachmentChanged { source, target, previous: None }
                if (*source, *target) == (aura, elf))).unwrap();
        assert!(entered.events.iter().any(|event| event.cause == Some(attach.id)
            && matches!(&event.kind, EventKind::ControlChanged { permanent, owner, previous, controller }
                if (*permanent, *owner, *previous, *controller) == (elf, B, B, A))));
        assert_eq!(game.trusted_state().object(elf).unwrap().controller, A);
        assert!(game.trusted_state().object(elf).unwrap().tapped);
        resolve(&mut game, &catalog);
        assert!(!game.trusted_state().object(elf).unwrap().tapped);

        pass_to(&mut game, B);
        let target = if remove_aura { aura } else { elf };
        paid_cast(&mut game, B, removal, Some(object(target)), if remove_aura { 2 } else { 3 });
        let killed = resolve(&mut game, &catalog);
        let grave_aura = reference(&game, "Abduction");
        move_once(&killed, aura, Zone::Battlefield, grave_aura, Zone::Graveyard);
        if remove_aura {
            assert_no_departure(&killed, elf);
            assert_eq!(game.trusted_state().object(elf).unwrap().controller, B);
            assert!(stack(game.trusted_state()).is_empty());
        } else {
            let corpse = reference(&game, "Llanowar Elves");
            move_once(&killed, elf, Zone::Battlefield, corpse, Zone::Graveyard);
            let death = events::departure(game.trusted_state(), elf).unwrap();
            assert_eq!((death.before.owner, death.effective().unwrap().controller), (B, A));
            let [trigger] = stack(game.trusted_state()) else { panic!("missing enchanted death trigger"); };
            assert_eq!(trigger.trigger_occurrence.unwrap().cause, death.event);
            let returned = resolve(&mut game, &catalog);
            let arrival = reference(&game, "Llanowar Elves");
            move_once(&returned, corpse, Zone::Graveyard, arrival, Zone::Battlefield);
            let actual = game.trusted_state().object(arrival).unwrap();
            assert_eq!((actual.owner, actual.controller, actual.tapped), (B, B, false));
            assert_eq!(reference(&game, "Abduction"), grave_aura);
        }
    }
}
aura_witness!(
    unholy_indenture_enters_with_one_extra_counter,
    "Unholy Indenture",
    "Swamp",
    3,
    B,
    false,
    AuraReturn::Host {
        controller: A,
        tapped: false,
        counter: true
    }
);
aura_witness!(
    fools_demise_has_independent_host_and_aura_returns,
    "Fool's Demise",
    "Island",
    5,
    B,
    false,
    AuraReturn::HostAndHand
);
aura_witness!(
    angelic_destiny_returns_the_aura_and_leaves_its_host_dead,
    "Angelic Destiny",
    "Plains",
    4,
    B,
    false,
    AuraReturn::Hand
);
aura_witness!(
    nurgles_rot_returns_the_aura_and_creates_a_demon,
    "Nurgle's Rot",
    "Swamp",
    1,
    B,
    false,
    AuraReturn::TokenAndHand
);

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn endless_evil_uses_the_hosts_horror_characteristic_at_death() {
    aura_case(
        "Endless Evil",
        "Island",
        3,
        "Hunted Horror",
        A,
        false,
        AuraReturn::Hand,
    );
    aura_case(
        "Endless Evil",
        "Island",
        3,
        "Grizzly Bears",
        A,
        false,
        AuraReturn::None,
    );
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn screams_from_within_waits_for_the_private_legal_host_and_skips_if_none() {
    aura_case(
        "Screams from Within",
        "Swamp",
        3,
        "Grizzly Bears",
        B,
        false,
        AuraReturn::None,
    );
    aura_case(
        "Screams from Within",
        "Swamp",
        3,
        "Grizzly Bears",
        B,
        false,
        AuraReturn::Attached,
    );
}

fn enduring(name: &'static str, land: &'static str, cost: u32) {
    let mut entries = vec![
        (name, A, Zone::Hand),
        ("Murder", B, Zone::Hand),
        ("Disenchant", B, Zone::Hand),
    ];
    lands(&mut entries, land, A, cost as usize);
    lands(&mut entries, "Swamp", B, 3);
    lands(&mut entries, "Plains", B, 2);
    let (catalog, mut game) = session("enduring-second-death", entries, A);
    paid_cast(&mut game, A, name, None, cost);
    resolve(&mut game, &catalog);
    let original = reference(&game, name);
    let old_facts = current_characteristics(game.trusted_state(), &catalog, original)
        .unwrap()
        .unwrap();
    assert!(old_facts.has_type(CardType::Creature) && old_facts.has_type(CardType::Enchantment));
    pass_to(&mut game, B);
    paid_cast(&mut game, B, "Murder", Some(object(original)), 3);
    let killed = resolve(&mut game, &catalog);
    let grave = reference(&game, name);
    move_once(&killed, original, Zone::Battlefield, grave, Zone::Graveyard);
    let [trigger] = stack(game.trusted_state()) else {
        panic!("expected the Enduring death trigger")
    };
    assert_eq!(trigger.object.source, Some(original));
    assert_eq!(trigger.object.program.card.as_str(), pin(name));
    assert!(trigger.object.targets.is_empty());
    let transition = resolve(&mut game, &catalog);
    let arrival = reference(&game, name);
    move_once(
        &transition,
        grave,
        Zone::Graveyard,
        arrival,
        Zone::Battlefield,
    );
    let facts = current_characteristics(game.trusted_state(), &catalog, arrival)
        .unwrap()
        .unwrap();
    assert_eq!(facts.controller, A);
    assert!(facts.has_type(CardType::Enchantment));
    assert!(!facts.has_type(CardType::Creature));
    assert!(facts.subtypes.is_empty());
    assert_eq!((facts.power, facts.toughness), (None, None));
    pass_to(&mut game, B);
    paid_cast(&mut game, B, "Disenchant", Some(object(arrival)), 2);
    let transition = resolve(&mut game, &catalog);
    move_once(
        &transition,
        arrival,
        Zone::Battlefield,
        reference(&game, name),
        Zone::Graveyard,
    );
    assert!(stack(game.trusted_state()).is_empty());
}

macro_rules! enduring_witness {
    ($selector:ident, $name:literal, $land:literal, $cost:literal) => {
        #[test]
        #[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
        fn $selector() {
            enduring($name, $land, $cost);
        }
    };
}

enduring_witness!(
    enduring_curiosity_returns_as_an_enchantment_and_only_once,
    "Enduring Curiosity",
    "Island",
    4
);
enduring_witness!(
    enduring_vitality_returns_as_an_enchantment_and_only_once,
    "Enduring Vitality",
    "Forest",
    3
);
enduring_witness!(
    enduring_innocence_returns_as_an_enchantment_and_only_once,
    "Enduring Innocence",
    "Plains",
    3
);
enduring_witness!(
    enduring_tenacity_returns_as_an_enchantment_and_only_once,
    "Enduring Tenacity",
    "Swamp",
    4
);

fn nominate(
    game: &mut Game,
    catalog: &Arc<Catalog>,
    name: &str,
    target: ObjectRef,
    denied: Option<ObjectRef>,
) {
    let issued = decision(game);
    let [offer] = issued.offers.as_slice() else {
        panic!("expected one trigger nomination")
    };
    let Action::ChooseTriggerTargets { ability } = &offer.action else {
        panic!("expected a triggered target")
    };
    assert_eq!(
        catalog.card_for_ability(ability).unwrap().id.as_str(),
        pin(name)
    );
    let value = ChoiceValue::Target {
        target: object(target),
    };
    let slot = offer
        .choices
        .iter()
        .find(|slot| slot.options.contains(&value))
        .unwrap();
    if let Some(wrong) = denied {
        let bad = ChoiceValue::Target {
            target: object(wrong),
        };
        assert!(!slot.options.contains(&bad));
        let invalid = command(
            game,
            |a| matches!(a, Action::ChooseTriggerTargets { .. }),
            vec![choose(&slot.id, bad)],
        );
        assert_denied(game, &invalid, ErrorCode::InvalidSelection);
    }
    choose_replayed(
        game,
        catalog,
        |a| matches!(a, Action::ChooseTriggerTargets { .. }),
        vec![choose(&slot.id, value)],
    );
    let frame = stack(game.trusted_state()).last().unwrap();
    assert_eq!(frame.object.targets, vec![object(target)]);
    assert_eq!(frame.object.program.card.as_str(), pin(name));
}

fn awaken_by_activation(
    game: &mut Game,
    catalog: &Arc<Catalog>,
    name: &str,
    target: ObjectRef,
    mana: u32,
) -> (Transition, ObjectRef) {
    let source = reference(game, name);
    let activation = |action: &Action| matches!(action, Action::Activate { source: card, .. } if *card == source);
    let issued = decision(game);
    let offer = issued
        .offers
        .iter()
        .find(|offer| activation(&offer.action))
        .unwrap();
    let value = ChoiceValue::Target {
        target: object(target),
    };
    let slot = offer
        .choices
        .iter()
        .find(|slot| slot.options.contains(&value))
        .unwrap();
    let bad = ChoiceValue::Target {
        target: object(source),
    };
    assert!(!slot.options.contains(&bad));
    let invalid = command(game, activation, vec![choose(&slot.id, bad)]);
    assert_denied(game, &invalid, ErrorCode::InvalidSelection);
    let live = command(game, activation, vec![choose(&slot.id, value)]);
    let mut replay = restore(game, catalog);
    let paid = replay_submit(game, &mut replay, &live);
    assert_paid(game, A, name, source, mana);
    let frame = stack(game.trusted_state()).last().unwrap();
    assert_eq!(frame.object.kind, StackKind::ActivatedAbility);
    assert_eq!(frame.object.source, Some(source));
    assert_eq!(frame.object.targets, vec![object(target)]);
    (paid, source)
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn apprentice_necromancer_pays_its_source_and_returns_with_haste_and_sacrifice() {
    let entries = vec![
        ("Apprentice Necromancer", A, Zone::Battlefield),
        ("Grizzly Bears", A, Zone::Graveyard),
        ("Swamp", A, Zone::Battlefield),
    ];
    let (catalog, mut game) = session("apprentice-source-sacrifice", entries, B);
    enter_step(&mut game, A, Step::PrecombatMain);
    let corpse = reference(&game, "Grizzly Bears");
    let (paid, source) =
        awaken_by_activation(&mut game, &catalog, "Apprentice Necromancer", corpse, 1);
    move_once(
        &paid,
        source,
        Zone::Battlefield,
        reference(&game, "Apprentice Necromancer"),
        Zone::Graveyard,
    );
    let transition = resolve(&mut game, &catalog);
    let arrival = reference(&game, "Grizzly Bears");
    move_once(
        &transition,
        corpse,
        Zone::Graveyard,
        arrival,
        Zone::Battlefield,
    );
    assert_has_haste(&game, &catalog, arrival, true);
    enter_step(&mut game, A, Step::End);
    delayed(&game, "Apprentice Necromancer", A, arrival);
    let transition = resolve(&mut game, &catalog);
    move_once(
        &transition,
        arrival,
        Zone::Battlefield,
        reference(&game, "Grizzly Bears"),
        Zone::Graveyard,
    );
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn whip_pays_tap_and_four_mana_then_replaces_destruction_with_exile() {
    let mut entries = vec![
        ("Whip of Erebos", A, Zone::Battlefield),
        ("Grizzly Bears", A, Zone::Graveyard),
        ("Murder", B, Zone::Hand),
    ];
    lands(&mut entries, "Swamp", A, 4);
    lands(&mut entries, "Swamp", B, 3);
    let (catalog, mut game) = session("whip-exile-replacement", entries, A);
    let corpse = reference(&game, "Grizzly Bears");
    let (_, source) = awaken_by_activation(&mut game, &catalog, "Whip of Erebos", corpse, 4);
    assert!(game.trusted_state().object(source).unwrap().tapped);
    let transition = resolve(&mut game, &catalog);
    let arrival = reference(&game, "Grizzly Bears");
    move_once(
        &transition,
        corpse,
        Zone::Graveyard,
        arrival,
        Zone::Battlefield,
    );
    assert_has_haste(&game, &catalog, arrival, true);
    let facts = current_characteristics(game.trusted_state(), &catalog, arrival)
        .unwrap()
        .unwrap();
    assert!(facts.has_keyword(Keyword::Lifelink));
    pass_to(&mut game, B);
    paid_cast(&mut game, B, "Murder", Some(object(arrival)), 3);
    let transition = resolve(&mut game, &catalog);
    move_once(
        &transition,
        arrival,
        Zone::Battlefield,
        reference(&game, "Grizzly Bears"),
        Zone::Exile,
    );
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn kami_of_industry_returns_small_noncreature_artifact_rejects_four_and_sacrifices() {
    let name = "Kami of Industry";
    let mut entries = vec![
        (name, A, Zone::Hand),
        ("Mind Stone", A, Zone::Graveyard),
        ("Icy Manipulator", A, Zone::Graveyard),
    ];
    lands(&mut entries, "Mountain", A, 5);
    let (catalog, mut game) = session("kami-artifact-reanimation", entries, A);
    let corpse = reference(&game, "Mind Stone");
    let wrong = reference(&game, "Icy Manipulator");
    paid_cast(&mut game, A, name, None, 5);
    resolve(&mut game, &catalog);
    nominate(&mut game, &catalog, name, corpse, Some(wrong));
    let transition = resolve(&mut game, &catalog);
    let arrival = reference(&game, "Mind Stone");
    move_once(
        &transition,
        corpse,
        Zone::Graveyard,
        arrival,
        Zone::Battlefield,
    );
    let facts = current_characteristics(game.trusted_state(), &catalog, arrival)
        .unwrap()
        .unwrap();
    assert!(facts.has_type(CardType::Artifact) && !facts.has_type(CardType::Creature));
    assert_has_haste(&game, &catalog, arrival, true);
    enter_step(&mut game, A, Step::End);
    delayed(&game, name, A, arrival);
    let transition = resolve(&mut game, &catalog);
    move_once(
        &transition,
        arrival,
        Zone::Battlefield,
        reference(&game, "Mind Stone"),
        Zone::Graveyard,
    );
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn balduvian_atrocity_needs_the_paid_kicker_and_the_legal_graveyard_target() {
    let name = "Balduvian Atrocity";
    for kicked in [false, true] {
        let mut entries = vec![
            (name, A, Zone::Hand),
            ("Grizzly Bears", A, Zone::Graveyard),
            ("Enduring Tenacity", A, Zone::Graveyard),
        ];
        lands(&mut entries, "Swamp", A, 3);
        lands(&mut entries, "Mountain", A, 1);
        let (catalog, mut game) = session("balduvian-kicker-return", entries, A);
        let corpse = reference(&game, "Grizzly Bears");
        let wrong = reference(&game, "Enduring Tenacity");
        let source = reference(&game, name);
        let inputs = if kicked {
            vec![choose("kicker", ChoiceValue::Option { id: "pay".into() })]
        } else {
            vec![]
        };
        let cast = command(
            &game,
            |act| matches!(act, Action::Cast { source: card, .. } if *card == source),
            inputs,
        );
        game.submit(&cast).unwrap();
        assert_paid(&game, A, name, source, if kicked { 4 } else { 3 });
        resolve(&mut game, &catalog);
        if !kicked {
            assert!(stack(game.trusted_state()).is_empty());
            assert!(
                !decision(&game)
                    .offers
                    .iter()
                    .any(|o| matches!(o.action, Action::ChooseTriggerTargets { .. }))
            );
            assert_eq!(
                game.trusted_state().object(corpse).unwrap().zone,
                Zone::Graveyard
            );
            continue;
        }
        nominate(&mut game, &catalog, name, corpse, Some(wrong));
        let transition = resolve(&mut game, &catalog);
        let arrival = reference(&game, "Grizzly Bears");
        move_once(
            &transition,
            corpse,
            Zone::Graveyard,
            arrival,
            Zone::Battlefield,
        );
        assert_has_haste(&game, &catalog, arrival, true);
        enter_step(&mut game, A, Step::End);
        delayed(&game, name, A, arrival);
        let transition = resolve(&mut game, &catalog);
        move_once(
            &transition,
            arrival,
            Zone::Battlefield,
            reference(&game, "Grizzly Bears"),
            Zone::Graveyard,
        );
    }
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn puppeteer_clique_waits_through_the_other_pilots_end_step() {
    let name = "Puppeteer Clique";
    let mut entries = vec![
        (name, A, Zone::Hand),
        ("Vedalken Orrery", A, Zone::Battlefield),
        ("Grizzly Bears", B, Zone::Graveyard),
        ("Savannah Lions", A, Zone::Graveyard),
    ];
    lands(&mut entries, "Swamp", A, 5);
    let (catalog, mut game) = session("clique-controller-next-end", entries, B);
    pass_to(&mut game, A);
    paid_cast(&mut game, A, name, None, 5);
    resolve(&mut game, &catalog);
    let corpse = reference(&game, "Grizzly Bears");
    let wrong = reference(&game, "Savannah Lions");
    nominate(&mut game, &catalog, name, corpse, Some(wrong));
    let transition = resolve(&mut game, &catalog);
    let arrival = reference(&game, "Grizzly Bears");
    move_once(
        &transition,
        corpse,
        Zone::Graveyard,
        arrival,
        Zone::Battlefield,
    );
    assert_eq!(game.trusted_state().object(arrival).unwrap().controller, A);
    enter_step(&mut game, B, Step::End);
    assert!(stack(game.trusted_state()).is_empty());
    enter_step(&mut game, A, Step::End);
    delayed(&game, name, A, arrival);
    assert_has_haste(&game, &catalog, arrival, true);
    let transition = resolve(&mut game, &catalog);
    move_once(
        &transition,
        arrival,
        Zone::Battlefield,
        reference(&game, "Grizzly Bears"),
        Zone::Exile,
    );
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn greasefang_returns_a_vehicle_with_haste_but_without_animating_it() {
    let name = "Greasefang, Okiba Boss";
    let entries = vec![
        (name, A, Zone::Hand),
        ("Sky Skiff", A, Zone::Graveyard),
        ("Mind Stone", A, Zone::Graveyard),
        ("Swamp", A, Zone::Battlefield),
        ("Plains", A, Zone::Battlefield),
        ("Island", A, Zone::Battlefield),
    ];
    let (catalog, mut game) = session("greasefang-vehicle", entries, A);
    paid_cast(&mut game, A, name, None, 3);
    resolve(&mut game, &catalog);
    enter_step(&mut game, A, Step::BeginningCombat);
    let corpse = reference(&game, "Sky Skiff");
    let wrong = reference(&game, "Mind Stone");
    nominate(&mut game, &catalog, name, corpse, Some(wrong));
    let transition = resolve(&mut game, &catalog);
    let arrival = reference(&game, "Sky Skiff");
    move_once(
        &transition,
        corpse,
        Zone::Graveyard,
        arrival,
        Zone::Battlefield,
    );
    let facts = current_characteristics(game.trusted_state(), &catalog, arrival)
        .unwrap()
        .unwrap();
    assert!(!facts.has_type(CardType::Creature));
    assert_has_haste(&game, &catalog, arrival, true);
    enter_step(&mut game, A, Step::End);
    delayed(&game, name, A, arrival);
    let transition = resolve(&mut game, &catalog);
    move_to_owner_hand_once(&game, &transition, arrival, Zone::Battlefield, A);
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn moira_and_teshar_reanimate_a_noncreature_after_a_paid_historic_cast() {
    let name = "Moira and Teshar";
    let mut entries = vec![
        (name, A, Zone::Battlefield),
        ("Sky Skiff", A, Zone::Hand),
        ("Mind Stone", A, Zone::Graveyard),
        ("Swamp", A, Zone::Graveyard),
        ("Disenchant", B, Zone::Hand),
    ];
    lands(&mut entries, "Island", A, 2);
    lands(&mut entries, "Plains", B, 2);
    let (catalog, mut game) = session("historic-cast-reanimation", entries, A);
    let corpse = reference(&game, "Mind Stone");
    let invalid = reference(&game, "Swamp");
    let source = reference(&game, "Sky Skiff");
    cast_named(&mut game, A, "Sky Skiff", None);
    assert_paid(&game, A, "Sky Skiff", source, 2);
    nominate(&mut game, &catalog, name, corpse, Some(invalid));
    let transition = resolve(&mut game, &catalog);
    let arrival = reference(&game, "Mind Stone");
    move_once(
        &transition,
        corpse,
        Zone::Graveyard,
        arrival,
        Zone::Battlefield,
    );
    assert_has_haste(&game, &catalog, arrival, true);
    pass_to(&mut game, B);
    paid_cast(&mut game, B, "Disenchant", Some(object(arrival)), 2);
    let transition = resolve(&mut game, &catalog);
    move_once(
        &transition,
        arrival,
        Zone::Battlefield,
        reference(&game, "Mind Stone"),
        Zone::Exile,
    );
    resolve(&mut game, &catalog);
}

#[test]
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6"]
fn return_upon_the_tide_counts_effective_elf_and_makes_two_tokens_before_priority() {
    for (name, count) in [
        ("Elvish Warrior", 2),
        ("Amoeboid Changeling", 2),
        ("Grizzly Bears", 0),
    ] {
        let mut entries = vec![
            ("Return Upon the Tide", A, Zone::Hand),
            (name, A, Zone::Graveyard),
        ];
        lands(&mut entries, "Swamp", A, 5);
        let (catalog, mut game) = session("tide-effective-elf", entries, A);
        let corpse = reference(&game, name);
        paid_cast(
            &mut game,
            A,
            "Return Upon the Tide",
            Some(object(corpse)),
            5,
        );
        let transition = resolve(&mut game, &catalog);
        let arrival = reference(&game, name);
        move_once(
            &transition,
            corpse,
            Zone::Graveyard,
            arrival,
            Zone::Battlefield,
        );
        let tokens = game
            .trusted_state()
            .battlefield()
            .filter(|card| card.kind.is_token())
            .collect::<Vec<_>>();
        assert_eq!(tokens.len(), count);
        for token in tokens {
            let facts = current_characteristics(game.trusted_state(), &catalog, token.reference())
                .unwrap()
                .unwrap();
            assert_eq!(
                (facts.controller, facts.power, facts.toughness),
                (A, Some(1), Some(1))
            );
            assert_eq!(facts.colors, vec![ManaColor::Green]);
            assert!(
                facts
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case("elf"))
            );
            assert!(
                facts
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case("warrior"))
            );
        }
        assert!(stack(game.trusted_state()).is_empty());
    }
}
const CARD_PINS: &[(&str, &str)] = &[
    ("Abduction", "d0e1904e-1a37-41f6-8582-b9ea794bb886"),
    (
        "Amoeboid Changeling",
        "68865793-daeb-4c55-80cb-12853f9f96c4",
    ),
    ("Angelic Destiny", "8ba36878-0816-44c7-b543-8ebfc28c2ecd"),
    (
        "Apprentice Necromancer",
        "d1a6aa5f-2ad6-4bc7-82f0-4262f66af730",
    ),
    ("Balduvian Atrocity", "0dcd13ab-37f9-4d66-8227-1e72d920f297"),
    ("Corpse Dance", "59b02ca7-e7bd-4820-ac32-87ea1a8c64c0"),
    ("Disenchant", "a7e97fa9-4b72-4548-b854-5be5f18a6f1a"),
    ("Elvish Warrior", "da587161-da7e-48ae-8af6-7f02ee71afd8"),
    ("Endless Evil", "05157e8e-4c8c-455e-a5a1-de8271951c51"),
    ("Enduring Curiosity", "9d2460c3-8eeb-4f35-b6f6-748c478664c7"),
    ("Enduring Innocence", "98a389f4-2905-47f3-b60e-3d4afb3e5cb0"),
    ("Enduring Tenacity", "98e698ae-1a69-469c-9cfb-0e3fedeb71d4"),
    ("Enduring Vitality", "3577c47e-76d3-4659-b922-31c4b74be3a0"),
    ("False Demise", "50ffa9f0-fb3b-4de4-b463-6d7ee8b5e93a"),
    (
        "Ferocity of the Hunt",
        "747a1b36-eb4f-44e6-9e5a-bb1a0259a471",
    ),
    ("Flicker of Fate", "d5b9d250-92f5-40d8-b962-4ae4adb466c8"),
    ("Fool's Demise", "d719b761-a35d-4cec-b3fe-f0fc64278677"),
    (
        "Footsteps of the Goryo",
        "d0e8d9f0-86e9-46b7-ba6f-2976ff9148d6",
    ),
    ("Forest", "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"),
    ("Llanowar Elves", "68954295-54e3-4303-a6bc-fc4547a4e3a3"),
    ("Fungal Fortitude", "cf73d2e7-584f-41d0-8fc7-50d886dcf9fe"),
    ("Grave Upheaval", "e5b43523-809a-4baf-b76d-9f59b82846b6"),
    (
        "Greasefang, Okiba Boss",
        "0129ffe2-389f-4e05-8a04-96461bac39a5",
    ),
    ("Grizzly Bears", "14c8f55d-d177-4c25-a931-ebeb9e6062a0"),
    ("Gruesome Encore", "f87bf51e-6218-4418-ae3e-98055e9601e4"),
    ("Hunted Horror", "3469463e-ed4d-44bb-81f3-42bbe09d34ad"),
    ("Icy Manipulator", "3608f1f7-8dc5-4dd1-ae91-c830e1de9529"),
    (
        "Isamaru, Hound of Konda",
        "cfb756dd-6fe1-430a-8f04-8b10cac62a86",
    ),
    ("Island", "b2c6aa39-2d2a-459c-a555-fb48ba993373"),
    ("Kami of Industry", "b308fa9a-3f69-4e59-9d4b-8007d9a2b1f1"),
    ("Macabre Mockery", "d66f7ee7-e9a1-4714-b79c-8c86c6b6d5dc"),
    ("Mind Stone", "c97361b5-af16-4a7b-af85-a429dbaf4ad2"),
    ("Minion's Return", "6cbe76c6-2b64-4389-b5f9-0b221cd92312"),
    ("Moira and Teshar", "445ad01c-c899-424d-8666-ee7bb2a6e535"),
    ("Mountain", "a3fb7228-e76b-4e96-a40e-20b5fed75685"),
    ("Murder", "938b4e2c-88d9-4637-bc00-e228920c9a78"),
    ("Necrogen Communion", "ff58459a-0015-4012-86c0-580da4e02676"),
    ("Nurgle's Rot", "1b01dcff-0639-4ed0-bd9e-f28429cb803d"),
    ("Plains", "bc71ebf6-2056-41f7-be35-b2e5c34afa99"),
    ("Puppeteer Clique", "00e0b103-892c-49b3-836d-867fff197bbd"),
    (
        "Return Upon the Tide",
        "b0bd6135-4257-4f71-bdfe-71fb3f7a36a5",
    ),
    ("Runeclaw Bear", "ec49dfcf-d16d-4621-af4b-4a6f09043221"),
    ("Savannah Lions", "60ba93eb-39e6-4af2-9c66-cd38f72daff2"),
    (
        "Screams from Within",
        "a3b3b9ae-1e48-481d-80a5-7e2a26cf2f50",
    ),
    ("Shade's Form", "682a6d77-e8cd-4bf2-b777-7793101e0fd3"),
    ("Shallow Grave", "9843d8a6-bcbf-40c2-8c41-316e97db9c62"),
    ("Sky Skiff", "f2c43b85-8c42-4b23-84c2-bec8d6230039"),
    ("Stifle", "b3b00911-ece7-4484-bc36-f211ce72b6cc"),
    ("Swamp", "56719f6a-1a6c-4c0a-8d21-18f7d7350b68"),
    ("Unhallowed Pact", "da1dd850-9118-42b9-8846-e6bd5042775c"),
    ("Unholy Indenture", "df8fe368-00eb-42fa-89d6-794fc61f8f8c"),
    ("Unsummon", "837182db-1bf3-4a2c-bd01-1af9d9873561"),
    ("Vedalken Orrery", "60d640a4-032b-4279-ac75-8f200ca776fb"),
    ("Whip of Erebos", "53987a39-c18c-4c13-b1ea-fd1b2a369f9e"),
];
