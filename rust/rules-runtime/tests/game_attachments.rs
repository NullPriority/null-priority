#![cfg(feature = "native-game")]

use _np_rules_native::game::artifacts::{Catalog, Keyword};
use _np_rules_native::game::attachments::{
    AuraEntry, AuraEntryFailure, AuraEntryProgress, AuraPlacement, current_object_attachment,
    prepare_aura_entry, resume_aura_entry,
};
use _np_rules_native::game::events::{EventKind, ZoneProposal, move_zone_attached};
use _np_rules_native::game::layers::current_characteristics;
use _np_rules_native::game::scheduler::{self, SchedulerEvent};
use _np_rules_native::game::state::{
    AttachmentTarget, Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectKind, ObjectRef,
    SeatId, Snapshot, State, Zone,
};
use _np_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Decision, Selection, Target,
};
use _np_rules_native::game::{ErrorCode, Game, Transition, Viewer};
use std::sync::Arc;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn catalog() -> Arc<Catalog> {
    let path =
        std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("set the audited M2.1 combined pack");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

fn definition(catalog: &Catalog, name: &str) -> String {
    catalog
        .cards()
        .find(|card| card.name == name)
        .unwrap_or_else(|| panic!("{name} is absent from the audited attachment pack"))
        .id
        .clone()
}

fn card(catalog: &Catalog, name: &str, owner: SeatId, zone: Zone) -> FixtureCard {
    FixtureCard {
        definition: definition(catalog, name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    }
}

fn fixture(cards: Vec<FixtureCard>) -> Fixture {
    Fixture {
        game_id: "attachment-contract".into(),
        seed: 173,
        first_player: A,
        config: GameConfig::default(),
        players: vec![
            FixturePlayer {
                label: "A".into(),
                life: 40,
            },
            FixturePlayer {
                label: "B".into(),
                life: 40,
            },
        ],
        cards,
    }
}

fn current(game: &Game) -> Decision {
    let actor = game.decision_owner().expect("game has a live decision");
    game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap()
}

fn command(
    game: &Game,
    matches_action: impl Fn(&Action) -> bool,
    choices: Vec<ChoiceInput>,
) -> Command {
    let decision = current(game);
    let offer = decision
        .offers
        .iter()
        .find(|offer| matches_action(&offer.action))
        .unwrap_or_else(|| panic!("missing expected offer in {:?}", decision.offers));
    Command {
        pilot: decision.actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection { choices },
    }
}

fn select_target(target: ObjectRef) -> Vec<ChoiceInput> {
    vec![ChoiceInput {
        slot: "target_0".into(),
        values: vec![ChoiceValue::Target {
            target: Target::Object { object: target },
        }],
    }]
}

fn pass(game: &mut Game) -> Transition {
    let response = command(game, |action| *action == Action::Pass, vec![]);
    game.submit(&response).unwrap()
}

fn resolve_top(game: &mut Game) -> Transition {
    let top = scheduler::stack(game.snapshot().state()).last().unwrap().id;
    for _ in 0..8 {
        let transition = pass(game);
        if scheduler::stack(game.snapshot().state())
            .iter()
            .all(|entry| entry.id != top)
        {
            return transition;
        }
    }
    panic!("top stack item did not resolve in the bounded witness");
}

fn objects(state: &State, catalog: &Catalog, name: &str, seat: SeatId) -> Vec<ObjectRef> {
    let key = definition(catalog, name);
    state
        .cards()
        .filter(|card| card.definition == key && card.controller == seat)
        .map(|card| card.reference())
        .collect()
}

fn object(game: &Game, catalog: &Catalog, name: &str, seat: SeatId) -> ObjectRef {
    let [exact] = *objects(game.snapshot().state(), catalog, name, seat).as_slice() else {
        panic!("expected exactly one {name} for {seat:?}");
    };
    exact
}

fn tap_mana(game: &mut Game, source: ObjectRef) {
    let activate = command(
        game,
        |action| {
            matches!(
                action, Action::Activate { source: candidate, .. } if *candidate == source
            )
        },
        vec![],
    );
    game.submit(&activate).unwrap();
}

fn cast(game: &mut Game, source: ObjectRef, target: Option<ObjectRef>) -> Transition {
    let choose = command(
        game,
        |action| matches!(action, Action::Cast { source: candidate, .. } if *candidate == source),
        target.map_or_else(Vec::new, select_target),
    );
    game.submit(&choose).unwrap()
}

fn bytes(game: &Game) -> Vec<u8> {
    serde_json::to_vec(&game.snapshot()).unwrap()
}

fn assert_browser_attachment(
    game: &Game,
    source: ObjectRef,
    zone: &str,
    target: Option<ObjectRef>,
) {
    let visible = game.observe(Viewer::Seat(B)).unwrap();
    let packet = _np_rules_native::game::view::browser::capture(&visible).unwrap();
    let players = &packet["state"]["players"];
    let card_row = |reference, zone: &str| {
        let card = visible.visible_card(reference).unwrap();
        let label = &visible.player(card.controller).unwrap().label;
        players[label.as_str()][zone]
            .as_array()
            .unwrap()
            .iter()
            .find(|row| row["id"].as_str() == Some(card.public_ref.as_str()))
            .unwrap()
    };
    let source = card_row(source, zone);
    if let Some(target) = target {
        assert_eq!(source["at"], card_row(target, "bf")["id"]);
    } else {
        assert!(source.get("at").is_none());
    }
}

#[test]
#[ignore = "requires the audited native V3 stateful roster"]
fn real_angelic_gift_enters_attached_and_distinguishes_targeting_at_resolution() {
    let catalog = catalog();
    for response in [
        None,
        Some(("Unsummon", "Island")),
        Some(("Blacksmith's Skill", "Plains")),
    ] {
        let (response_card, response_land) = response.unwrap_or(("Unsummon", "Island"));
        let mut game = Game::from_checked_fixture(
            Arc::clone(&catalog),
            fixture(vec![
                card(&catalog, "Angelic Gift", A, Zone::Hand),
                card(&catalog, "Plains", A, Zone::Battlefield),
                card(&catalog, "Plains", A, Zone::Battlefield),
                card(&catalog, "Mountain", A, Zone::Library),
                card(&catalog, "Vampire Nighthawk", A, Zone::Battlefield),
                card(&catalog, "Grizzly Bears", B, Zone::Battlefield),
                card(&catalog, response_land, B, Zone::Battlefield),
                card(&catalog, response_card, B, Zone::Hand),
            ]),
        )
        .unwrap();
        let aura = object(&game, &catalog, "Angelic Gift", A);
        let foreign = object(&game, &catalog, "Grizzly Bears", B);
        let lands = objects(game.snapshot().state(), &catalog, "Plains", A);
        for land in lands {
            tap_mana(&mut game, land);
        }
        let paid = cast(&mut game, aura, Some(foreign));
        assert!(!paid.events.iter().any(|event| matches!(
            event.kind,
            EventKind::ZoneChanged {
                destination: Zone::Battlefield,
                ..
            }
        )));
        if let Some((instant, land)) = response {
            pass(&mut game);
            assert_eq!(game.decision_owner(), Some(B));
            let source = object(&game, &catalog, land, B);
            tap_mana(&mut game, source);
            let spell = object(&game, &catalog, instant, B);
            cast(&mut game, spell, Some(foreign));
            resolve_top(&mut game);
            let resolved = resolve_top(&mut game);
            assert!(resolved.events.iter().any(|event| matches!(
                event.kind,
                EventKind::Scheduler(SchedulerEvent::StackFizzled { .. })
            )));
            let snapshot = game.snapshot();
            assert_eq!(
                snapshot.state().card(aura.id).unwrap().zone,
                Zone::Graveyard
            );
            let fizzled_aura = snapshot.state().card(aura.id).unwrap().reference();
            assert_browser_attachment(&game, fizzled_aura, "gy", None);
            assert_eq!(snapshot.state().objects_in(A, Zone::Library).len(), 1);
            assert!(scheduler::stack(snapshot.state()).is_empty());
            if instant == "Blacksmith's Skill" {
                let state = snapshot.state();
                assert!(
                    current_characteristics(state, &catalog, foreign)
                        .unwrap()
                        .unwrap()
                        .has_keyword(Keyword::Hexproof)
                );
                let grave = state.card(aura.id).unwrap();
                let enchant = catalog
                    .card(&grave.definition)
                    .unwrap()
                    .aura_enchant
                    .as_ref()
                    .unwrap();
                let noncast = prepare_aura_entry(
                    state,
                    &catalog,
                    enchant,
                    grave.reference(),
                    A,
                    AuraEntry::EffectRecipient(foreign),
                )
                .unwrap();
                assert!(matches!(noncast, AuraEntryProgress::Attach(prepared)
                    if prepared.recipient == AttachmentTarget::Object(foreign) && prepared.placement == AuraPlacement::Effect));
            }
            continue;
        }

        let entry = resolve_top(&mut game);
        let snapshot = game.snapshot();
        let state = snapshot.state();
        let new_aura = state.card(aura.id).unwrap();
        assert_eq!((new_aura.zone, new_aura.controller), (Zone::Battlefield, A));
        assert_eq!(
            new_aura.attached_to,
            Some(AttachmentTarget::Object(foreign))
        );
        assert!(
            state
                .object(foreign)
                .unwrap()
                .attachments
                .contains(&new_aura.reference())
        );
        assert!(new_aura.attachment_timestamp.is_some());
        assert_browser_attachment(&game, new_aura.reference(), "bf", Some(foreign));
        assert!(
            current_characteristics(state, &catalog, foreign)
                .unwrap()
                .unwrap()
                .has_keyword(Keyword::Flying)
        );
        assert!(entry.events.iter().any(|event| matches!(event.kind,
            EventKind::ZoneChanged { to: Some(target), destination: Zone::Battlefield, .. }
                if target == new_aura.reference())));
        assert_eq!(
            scheduler::stack(state).len(),
            1,
            "one already-attached Aura arrival placed the draw"
        );
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let mut restored = Game::restore(
            Arc::clone(&catalog),
            serde_json::from_slice::<Snapshot>(&bytes(&game)).unwrap(),
        )
        .unwrap();
        resolve_top(&mut game);
        resolve_top(&mut restored);
        assert_eq!(bytes(&game), bytes(&restored));
        assert_eq!(
            game.observe(Viewer::Seat(A))
                .unwrap()
                .player(A)
                .unwrap()
                .hand_count,
            1
        );
        let opponent = game.observe(Viewer::Seat(B)).unwrap();
        assert_eq!(opponent.player(A).unwrap().hand_count, 1);
        assert!(
            opponent
                .player(A)
                .unwrap()
                .hand
                .iter()
                .all(|row| row.definition.is_none())
        );
        let attached_incarnation = new_aura.reference();
        pass(&mut game);
        assert_eq!(game.decision_owner(), Some(B));
        let island = object(&game, &catalog, "Island", B);
        tap_mana(&mut game, island);
        let unsummon = object(&game, &catalog, "Unsummon", B);
        cast(&mut game, unsummon, Some(foreign));
        let settled = resolve_top(&mut game);
        let host_left = settled.events.iter().position(|event| matches!(
            event.kind,
            EventKind::ZoneChanged { from: Some(object), destination: Zone::Hand, .. } if object == foreign
        )).unwrap();
        let aura_died = settled
            .events
            .iter()
            .position(|event| {
                matches!(
                    event.kind,
                    EventKind::ZoneChanged { from: Some(object), destination: Zone::Graveyard, .. }
                        if object == attached_incarnation
                )
            })
            .unwrap();
        assert!(host_left < aura_died);
        let after = game.snapshot();
        let departed = after.state().card(aura.id).unwrap();
        assert_eq!(departed.zone, Zone::Graveyard);
        assert!(departed.attached_to.is_none());
        assert!(departed.attachment_timestamp.is_none());
    }
}

#[test]
#[ignore = "requires the audited native V3 stateful roster"]
fn creature_auras_bind_current_controller_stats_and_single_token_result() {
    let catalog = catalog();
    for (aura_name, land, expected_power, expected_toughness, keyword) in [
        ("Goblin War Paint", "Mountain", 2, 4, Some(Keyword::Haste)),
        (
            "Cartouche of Solidarity",
            "Plains",
            1,
            3,
            Some(Keyword::FirstStrike),
        ),
        ("All That Glitters", "Plains", 3, 5, None),
    ] {
        let mut game = Game::from_checked_fixture(
            Arc::clone(&catalog),
            fixture(vec![
                card(&catalog, aura_name, A, Zone::Hand),
                card(&catalog, land, A, Zone::Battlefield),
                card(&catalog, land, A, Zone::Battlefield),
                card(&catalog, "Ornithopter", A, Zone::Battlefield),
                card(&catalog, "Ornithopter", B, Zone::Battlefield),
                card(&catalog, "Bonesplitter", A, Zone::Battlefield),
                card(&catalog, "Bonesplitter", B, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let aura = object(&game, &catalog, aura_name, A);
        let own = object(&game, &catalog, "Ornithopter", A);
        let foreign = object(&game, &catalog, "Ornithopter", B);
        for source in objects(game.snapshot().state(), &catalog, land, A) {
            tap_mana(&mut game, source);
        }
        let selected = if aura_name == "All That Glitters" {
            foreign
        } else {
            own
        };
        if aura_name == "Cartouche of Solidarity" {
            let forbidden = command(
                &game,
                |action| {
                    matches!(
                        action, Action::Cast { source, .. } if *source == aura
                    )
                },
                select_target(foreign),
            );
            let before = bytes(&game);
            assert_eq!(
                game.submit(&forbidden).unwrap_err().code,
                ErrorCode::InvalidSelection
            );
            assert_eq!(bytes(&game), before);
        }
        cast(&mut game, aura, Some(selected));
        resolve_top(&mut game);
        let facts = current_characteristics(game.snapshot().state(), &catalog, selected)
            .unwrap()
            .unwrap();
        assert_eq!(
            (facts.power, facts.toughness),
            (Some(expected_power), Some(expected_toughness))
        );
        if let Some(keyword) = keyword {
            assert!(facts.has_keyword(keyword));
        }
        if aura_name == "Cartouche of Solidarity" {
            resolve_top(&mut game);
            let snapshot = game.snapshot();
            let tokens: Vec<_> = snapshot
                .state()
                .cards()
                .filter(|card| {
                    card.kind == ObjectKind::Token
                        && card.owner == A
                        && card.zone == Zone::Battlefield
                })
                .collect();
            assert_eq!(tokens.len(), 1);
            let warrior = catalog.card(&tokens[0].definition).unwrap();
            assert!(
                warrior
                    .subtypes
                    .iter()
                    .any(|kind| kind.eq_ignore_ascii_case("warrior"))
            );
            assert!(warrior.keywords.contains(&Keyword::Vigilance));
        }
    }
}

#[test]
#[ignore = "requires the audited native V3 stateful roster"]
fn maul_targets_on_entry_and_equipment_stamps_change_only_for_new_links() {
    let catalog = catalog();
    let mut cards = vec![
        card(&catalog, "Maul of the Skyclaves", A, Zone::Hand),
        card(&catalog, "Ornithopter", A, Zone::Battlefield),
        card(&catalog, "Vampire Nighthawk", A, Zone::Battlefield),
        card(&catalog, "Bonesplitter", A, Zone::Battlefield),
    ];
    cards.extend((0..6).map(|_| card(&catalog, "Plains", A, Zone::Battlefield)));
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), fixture(cards)).unwrap();
    let maul = object(&game, &catalog, "Maul of the Skyclaves", A);
    let first = object(&game, &catalog, "Ornithopter", A);
    let second = object(&game, &catalog, "Vampire Nighthawk", A);
    let splitter = object(&game, &catalog, "Bonesplitter", A);
    let lands = objects(game.snapshot().state(), &catalog, "Plains", A);
    for &land in &lands[..3] {
        tap_mana(&mut game, land);
    }
    cast(&mut game, maul, None);
    resolve_top(&mut game);
    let new_maul = object(&game, &catalog, "Maul of the Skyclaves", A);
    assert!(
        game.snapshot()
            .state()
            .object(new_maul)
            .unwrap()
            .attached_to
            .is_none()
    );
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let triggered = command(
        &game,
        |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        select_target(first),
    );
    game.submit(&triggered).unwrap();
    let arrived = resolve_top(&mut game);
    assert!(arrived.events.iter().any(|event| matches!(event.kind,
        EventKind::AttachmentChanged { source, target, previous: None }
            if source == new_maul && target == first)));
    assert_browser_attachment(&game, new_maul, "bf", Some(first));
    let facts = current_characteristics(game.snapshot().state(), &catalog, first)
        .unwrap()
        .unwrap();
    assert_eq!((facts.power, facts.toughness), (Some(2), Some(4)));
    assert!(facts.has_keyword(Keyword::FirstStrike));

    let mut old_stamp = None;
    for (&land, target) in lands[3..].iter().zip([first, first, second]) {
        tap_mana(&mut game, land);
        let previous = current_object_attachment(game.snapshot().state(), splitter).unwrap();
        let activate = command(
            &game,
            |action| {
                matches!(
                    action, Action::Activate { source, .. } if *source == splitter
                )
            },
            select_target(target),
        );
        game.submit(&activate).unwrap();
        let resolved = resolve_top(&mut game);
        let link = current_object_attachment(game.snapshot().state(), splitter)
            .unwrap()
            .unwrap();
        let stamp = link
            .timestamp
            .expect("a real attachment has an ordering stamp");
        assert_eq!(link.recipient, target);
        if previous.is_some_and(|link| link.recipient == target) {
            assert_eq!(Some(stamp), old_stamp);
            assert!(
                !resolved
                    .events
                    .iter()
                    .any(|event| matches!(event.kind, EventKind::AttachmentChanged { .. }))
            );
        } else if let Some(old) = old_stamp {
            assert!(stamp > old);
        }
        old_stamp = Some(stamp);
    }
    let snapshot = game.snapshot();
    assert!(
        !snapshot
            .state()
            .object(first)
            .unwrap()
            .attachments
            .contains(&splitter)
    );
    assert!(
        snapshot
            .state()
            .object(second)
            .unwrap()
            .attachments
            .contains(&splitter)
    );
    Game::restore(catalog, snapshot).unwrap();
}

#[test]
#[ignore = "requires the audited native V3 stateful roster"]
fn real_aura_noncast_preflight_keeps_zero_distinct_from_a_single_mandatory_choice() {
    let catalog = catalog();
    let aura = definition(&catalog, "Angelic Gift");
    let spec = catalog.card(&aura).unwrap().aura_enchant.as_ref().unwrap();
    for (recipients, expected) in [(0, 0), (1, 1), (2, 2)] {
        let mut rows = vec![card(&catalog, "Angelic Gift", A, Zone::Graveyard)];
        rows.extend(
            (0..recipients).map(|_| card(&catalog, "Vampire Nighthawk", B, Zone::Battlefield)),
        );
        let mut state = State::from_fixture(&catalog, fixture(rows)).unwrap();
        let source = state
            .cards()
            .find(|card| card.definition == aura)
            .unwrap()
            .reference();
        let before = state.timestamp();
        let progress =
            prepare_aura_entry(&state, &catalog, spec, source, B, AuraEntry::Unspecified).unwrap();
        if expected == 0 {
            assert_eq!(
                progress,
                AuraEntryProgress::NoEntry(AuraEntryFailure::RemainInOrigin)
            );
        } else {
            let AuraEntryProgress::Choose(choice) = progress else {
                panic!("expected a mandatory noncast recipient choice");
            };
            assert_eq!(choice.controller, B);
            assert_eq!(choice.candidates.len(), expected);
            let selected = choice.candidates[0];
            let prepared = resume_aura_entry(&state, &catalog, spec, &choice, selected).unwrap();
            assert_eq!(
                (prepared.source, prepared.recipient, prepared.placement),
                (source, AttachmentTarget::Object(selected), AuraPlacement::Effect)
            );
            assert_eq!(
                resume_aura_entry(&state, &catalog, spec, &choice, source)
                    .unwrap_err()
                    .code,
                ErrorCode::InvalidSelection
            );
            assert_eq!(state.object(source).unwrap().zone, Zone::Graveyard);
            assert_eq!(state.timestamp(), before);

            let request =
                ZoneProposal::for_object(&state, source, Zone::Battlefield, Some(B)).unwrap();
            let arrival =
                move_zone_attached(&mut state, &catalog, request, spec, prepared).unwrap();
            assert_eq!(arrival.previous, source);
            let entered = state.object(arrival.object).unwrap();
            assert_eq!((entered.owner, entered.controller), (A, B));
            assert_eq!(
                entered.attached_to,
                Some(AttachmentTarget::Object(selected))
            );
            assert!(entered.attachment_timestamp.is_some());
            assert!(
                state
                    .object(selected)
                    .unwrap()
                    .attachments
                    .contains(&arrival.object)
            );
            continue;
        }
        assert_eq!(state.object(source).unwrap().zone, Zone::Graveyard);
        assert_eq!(state.timestamp(), before);
    }
}

fn v4_catalog() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4")
        .expect("set the wider audited M2.2 attachment pack");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

#[test]
#[ignore = "requires the audited V4 attachment and mana witnesses"]
fn wild_growth_attached_to_foreign_land_adds_mana_to_the_actual_activator() {
    let catalog = v4_catalog();
    let mut game = Game::from_checked_fixture(
        Arc::clone(&catalog),
        fixture(vec![
            card(&catalog, "Wild Growth", A, Zone::Hand),
            card(&catalog, "Forest", A, Zone::Battlefield),
            card(&catalog, "Island", B, Zone::Battlefield),
            card(&catalog, "Grizzly Bears", B, Zone::Battlefield),
        ]),
    )
    .unwrap();
    let aura = object(&game, &catalog, "Wild Growth", A);
    let forest = object(&game, &catalog, "Forest", A);
    let island = object(&game, &catalog, "Island", B);
    let creature = object(&game, &catalog, "Grizzly Bears", B);
    tap_mana(&mut game, forest);
    let wrong = command(
        &game,
        |action| matches!(action, Action::Cast { source, .. } if *source == aura),
        select_target(creature),
    );
    let before = bytes(&game);
    assert_eq!(
        game.submit(&wrong).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(bytes(&game), before);
    cast(&mut game, aura, Some(island));
    resolve_top(&mut game);
    let new_aura = object(&game, &catalog, "Wild Growth", A);
    assert_browser_attachment(&game, new_aura, "bf", Some(island));
    pass(&mut game);
    assert_eq!(game.decision_owner(), Some(B));
    tap_mana(&mut game, island);
    let visible = game.observe(Viewer::Seat(B)).unwrap();
    assert_eq!(visible.player(B).unwrap().mana, [0, 1, 0, 0, 1, 0]);
    assert_eq!(visible.player(A).unwrap().mana, [0; 6]);
    assert!(scheduler::stack(game.snapshot().state()).is_empty());
    assert_eq!(game.decision_owner(), Some(B));
}

#[test]
#[ignore = "requires the audited V4 Glaring Aegis"]
fn glaring_aegis_names_an_independent_opponent_creature_after_entering_attached() {
    let catalog = v4_catalog();
    let mut game = Game::from_checked_fixture(
        Arc::clone(&catalog),
        fixture(vec![
            card(&catalog, "Glaring Aegis", A, Zone::Hand),
            card(&catalog, "Plains", A, Zone::Battlefield),
            card(&catalog, "Ornithopter", A, Zone::Battlefield),
            card(&catalog, "Grizzly Bears", B, Zone::Battlefield),
        ]),
    )
    .unwrap();
    let aura = object(&game, &catalog, "Glaring Aegis", A);
    let land = object(&game, &catalog, "Plains", A);
    let host = object(&game, &catalog, "Ornithopter", A);
    let opponent = object(&game, &catalog, "Grizzly Bears", B);
    tap_mana(&mut game, land);
    cast(&mut game, aura, Some(host));
    resolve_top(&mut game);
    let entered = object(&game, &catalog, "Glaring Aegis", A);
    assert_browser_attachment(&game, entered, "bf", Some(host));
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    assert!(!game.snapshot().state().object(opponent).unwrap().tapped);

    let wrong = command(
        &game,
        |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        select_target(host),
    );
    let before = bytes(&game);
    assert_eq!(
        game.submit(&wrong).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(bytes(&game), before);
    let correct = command(
        &game,
        |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        select_target(opponent),
    );
    game.submit(&correct).unwrap();
    resolve_top(&mut game);
    let snapshot = game.snapshot();
    assert!(snapshot.state().object(opponent).unwrap().tapped);
    assert!(!snapshot.state().object(host).unwrap().tapped);
    assert_browser_attachment(&game, entered, "bf", Some(host));
}

#[test]
#[ignore = "requires the audited wider V4 Lightning Greaves witness"]
fn lightning_greaves_shroud_blocks_your_own_equip_and_follows_only_the_current_link() {
    let catalog = v4_catalog();
    let mut game = Game::from_checked_fixture(
        Arc::clone(&catalog),
        fixture(vec![
            card(&catalog, "Lightning Greaves", A, Zone::Battlefield),
            card(&catalog, "Grizzly Bears", A, Zone::Battlefield),
            card(&catalog, "Ornithopter", A, Zone::Battlefield),
            card(&catalog, "Plains", A, Zone::Battlefield),
            card(&catalog, "Blacksmith's Skill", A, Zone::Hand),
        ]),
    )
    .unwrap();
    let greaves = object(&game, &catalog, "Lightning Greaves", A);
    let first = object(&game, &catalog, "Grizzly Bears", A);
    let second = object(&game, &catalog, "Ornithopter", A);
    let skill = object(&game, &catalog, "Blacksmith's Skill", A);
    let land = object(&game, &catalog, "Plains", A);
    let equip = |game: &Game, recipient| {
        command(
            game,
            |action| matches!(action, Action::Activate { source, .. } if *source == greaves),
            select_target(recipient),
        )
    };
    let first_equip = equip(&game, first);
    game.submit(&first_equip).unwrap();
    resolve_top(&mut game);
    assert_browser_attachment(&game, greaves, "bf", Some(first));
    let first_link = current_object_attachment(game.snapshot().state(), greaves)
        .unwrap()
        .unwrap();
    let current_facts = |game: &Game, recipient| {
        current_characteristics(game.snapshot().state(), &catalog, recipient)
            .unwrap()
            .unwrap()
    };
    assert!(current_facts(&game, first).has_keyword(Keyword::Shroud));
    assert!(current_facts(&game, first).has_keyword(Keyword::Haste));

    tap_mana(&mut game, land);
    let own_skill = |game: &Game| {
        command(
            game,
            |action| matches!(action, Action::Cast { source, .. } if *source == skill),
            select_target(first),
        )
    };
    for illegal in [equip(&game, first), own_skill(&game)] {
        let prior = bytes(&game);
        assert_eq!(
            game.submit(&illegal).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(bytes(&game), prior);
    }
    let second_equip = equip(&game, second);
    game.submit(&second_equip).unwrap();
    resolve_top(&mut game);
    assert_browser_attachment(&game, greaves, "bf", Some(second));
    let moved_link = current_object_attachment(game.snapshot().state(), greaves)
        .unwrap()
        .unwrap();
    assert_eq!(moved_link.recipient, second);
    assert!(moved_link.timestamp.unwrap() > first_link.timestamp.unwrap());
    assert!(current_facts(&game, second).has_keyword(Keyword::Shroud));
    assert!(!current_facts(&game, first).has_keyword(Keyword::Shroud));

    let legal = own_skill(&game);
    game.submit(&legal).unwrap();
    resolve_top(&mut game);
    assert!(current_facts(&game, first).has_keyword(Keyword::Hexproof));
}

#[test]
#[ignore = "requires the audited wider V4 Darksteel equipment witness"]
fn darksteel_equipment_survives_destruction_and_plate_protects_only_its_current_carrier() {
    let catalog = v4_catalog();
    for (destroyed_target, expected_zone) in [
        ("Darksteel Plate", Zone::Battlefield),
        ("Darksteel Axe", Zone::Battlefield),
        ("Bonesplitter", Zone::Graveyard),
    ] {
        let mut cards = vec![
            card(&catalog, "Darksteel Plate", A, Zone::Battlefield),
            card(&catalog, "Darksteel Axe", A, Zone::Battlefield),
            card(&catalog, "Bonesplitter", A, Zone::Battlefield),
            card(&catalog, "Grizzly Bears", A, Zone::Battlefield),
            card(&catalog, "Ornithopter", A, Zone::Battlefield),
            card(&catalog, "Reclamation Sage", A, Zone::Hand),
        ];
        cards.extend((0..7).map(|_| card(&catalog, "Forest", A, Zone::Battlefield)));
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), fixture(cards)).unwrap();
        let plate = object(&game, &catalog, "Darksteel Plate", A);
        let sage = object(&game, &catalog, "Reclamation Sage", A);
        let target = object(&game, &catalog, destroyed_target, A);
        let first = object(&game, &catalog, "Grizzly Bears", A);
        let second = object(&game, &catalog, "Ornithopter", A);
        let lands = objects(game.snapshot().state(), &catalog, "Forest", A);
        let indestructible = |game: &Game, source| {
            current_characteristics(game.snapshot().state(), &catalog, source)
                .unwrap()
                .unwrap()
                .has_keyword(Keyword::Indestructible)
        };

        assert!(indestructible(&game, plate));
        assert!(!indestructible(&game, first));
        assert!(!indestructible(&game, second));
        for (&recipient, resources) in [first, second].iter().zip(lands[..4].chunks_exact(2)) {
            for &land in resources {
                tap_mana(&mut game, land);
            }
            let equip = command(
                &game,
                |action| matches!(action, Action::Activate { source, .. } if *source == plate),
                select_target(recipient),
            );
            game.submit(&equip).unwrap();
            resolve_top(&mut game);
            assert_browser_attachment(&game, plate, "bf", Some(recipient));
            assert_eq!(indestructible(&game, first), recipient == first);
            assert_eq!(indestructible(&game, second), recipient == second);
            assert!(indestructible(&game, plate));
        }

        for &land in &lands[4..] {
            tap_mana(&mut game, land);
        }
        cast(&mut game, sage, None);
        resolve_top(&mut game);
        let nominate = command(
            &game,
            |action| matches!(action, Action::ChooseTriggerTargets { .. }),
            select_target(target),
        );
        game.submit(&nominate).unwrap();
        for _ in 0..4 {
            if current(&game)
                .offers
                .iter()
                .any(|offer| offer.action == Action::Choose)
            {
                break;
            }
            pass(&mut game);
        }
        let apply = command(
            &game,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: "optional_effect".into(),
                values: vec![ChoiceValue::Option { id: "apply".into() }],
            }],
        );
        game.submit(&apply).unwrap();
        let snapshot = game.snapshot();
        let survivor = snapshot.state().card(target.id).unwrap();
        assert_eq!(survivor.zone, expected_zone);
        assert_eq!(
            survivor.reference() == target,
            expected_zone == Zone::Battlefield
        );
        assert_browser_attachment(&game, plate, "bf", Some(second));
        assert!(indestructible(&game, second));
        assert!(!indestructible(&game, first));
    }
}

#[test]
#[ignore = "requires the reviewed M2.3 Quick-Draw Dagger source"]
fn quick_draw_dagger_flashes_during_combat_and_grants_first_strike_after_source_departure() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5")
        .expect("set the audited V5 Powder Crew witness pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    for remove_source in [false, true] {
        let mut cards = vec![
            card(&catalog, "Quick-Draw Dagger", A, Zone::Hand),
            card(&catalog, "Grizzly Bears", A, Zone::Battlefield),
            card(&catalog, "Grizzly Bears", B, Zone::Battlefield),
            card(&catalog, "Vampire Nighthawk", A, Zone::Battlefield),
        ];
        cards.extend((0..3).map(|_| card(&catalog, "Plains", A, Zone::Battlefield)));
        if remove_source {
            cards.push(card(&catalog, "Return to Nature", B, Zone::Hand));
            cards.extend((0..2).map(|_| card(&catalog, "Forest", B, Zone::Battlefield)));
        }
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), fixture(cards)).unwrap();
        for _ in 0..8 {
            if scheduler::turn(game.snapshot().state()).step == scheduler::Step::BeginningCombat
                && game.decision_owner() == Some(A)
            {
                break;
            }
            pass(&mut game);
        }
        assert_eq!(
            scheduler::turn(game.snapshot().state()).step,
            scheduler::Step::BeginningCombat,
        );
        assert_eq!(game.decision_owner(), Some(A));
        for source in objects(game.snapshot().state(), &catalog, "Plains", A) {
            tap_mana(&mut game, source);
        }
        let dagger = object(&game, &catalog, "Quick-Draw Dagger", A);
        let host = object(&game, &catalog, "Grizzly Bears", A);
        let opponent = object(&game, &catalog, "Grizzly Bears", B);
        cast(&mut game, dagger, None);
        resolve_top(&mut game);
        let current_dagger = object(&game, &catalog, "Quick-Draw Dagger", A);
        let nominate = |game: &Game, creature| {
            command(
                game,
                |action| matches!(action, Action::ChooseTriggerTargets { .. }),
                select_target(creature),
            )
        };
        let wrong = nominate(&game, opponent);
        let before = bytes(&game);
        assert_eq!(
            game.submit(&wrong).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(bytes(&game), before);
        let selected = nominate(&game, host);
        game.submit(&selected).unwrap();

        if remove_source {
            pass(&mut game);
            assert_eq!(game.decision_owner(), Some(B));
            for source in objects(game.snapshot().state(), &catalog, "Forest", B) {
                tap_mana(&mut game, source);
            }
            let spell = object(&game, &catalog, "Return to Nature", B);
            let destroy = command(
                &game,
                |action| matches!(action, Action::Cast { source, .. } if *source == spell),
                vec![
                    ChoiceInput {
                        slot: "mode".into(),
                        values: vec![ChoiceValue::Option {
                            id: "mode_0".into(),
                        }],
                    },
                    ChoiceInput {
                        slot: "mode_0_target_0".into(),
                        values: vec![ChoiceValue::Target {
                            target: Target::Object {
                                object: current_dagger,
                            },
                        }],
                    },
                ],
            );
            game.submit(&destroy).unwrap();
            resolve_top(&mut game);
        }
        resolve_top(&mut game);
        let snapshot = game.snapshot();
        let state = snapshot.state();
        let effective = current_characteristics(state, &catalog, host)
            .unwrap()
            .unwrap();
        assert!(effective.has_keyword(Keyword::FirstStrike));
        if remove_source {
            assert_eq!(state.card(dagger.id).unwrap().zone, Zone::Graveyard);
            assert!(
                current_object_attachment(state, current_dagger)
                    .unwrap()
                    .is_none()
            );
            assert_eq!(effective.power, Some(2));
        } else {
            assert_browser_attachment(&game, current_dagger, "bf", Some(host));
            assert_eq!(effective.power, Some(3));

            use _np_rules_native::game::combat::{CombatEvent, declaration_slot_id};
            let ordinary = object(&game, &catalog, "Vampire Nighthawk", A);
            let before_damage = game.snapshot();
            let expected_turn = scheduler::turn(before_damage.state()).number;
            let mut ended = false;
            for _ in 0..24 {
                if scheduler::turn(game.snapshot().state()).step == scheduler::Step::EndCombat {
                    ended = true;
                    break;
                }
                let pending = current(&game);
                let attack = pending
                    .offers
                    .iter()
                    .any(|row| row.action == Action::DeclareAttackers);
                let block = pending
                    .offers
                    .iter()
                    .any(|row| row.action == Action::DeclareBlockers);
                let action = if attack {
                    Action::DeclareAttackers
                } else if block {
                    Action::DeclareBlockers
                } else {
                    Action::Pass
                };
                let selected = if attack {
                    [host, ordinary]
                        .into_iter()
                        .map(|source| ChoiceInput {
                            slot: declaration_slot_id(source),
                            values: vec![ChoiceValue::Target {
                                target: Target::Player { seat: B },
                            }],
                        })
                        .collect()
                } else {
                    vec![]
                };
                let reply = command(&game, |candidate| *candidate == action, selected);
                game.submit(&reply).unwrap();
            }
            assert!(ended);
            let damage_snapshot = game.snapshot();
            let state = damage_snapshot.state();
            let expected = [(1, true, host, 3), (2, false, ordinary, 2)];
            let received: Vec<_> = _np_rules_native::game::events::journal(state)
                .iter()
                .filter_map(|row| match &row.kind {
                    EventKind::Combat(CombatEvent::DamageCommitted {
                        turn,
                        step,
                        first_strike,
                        damage,
                    }) => Some((*turn, *step, *first_strike, damage)),
                    _ => None,
                })
                .collect();
            assert_eq!(received.len(), expected.len());
            for ((turn, step, first_strike, hits), (index, first, source, dealt)) in
                received.into_iter().zip(expected)
            {
                assert_eq!((turn, step, first_strike), (expected_turn, index, first));
                let [hit] = hits.as_slice() else {
                    panic!("one actual source in each strike phase");
                };
                assert!(matches!(
                    _np_rules_native::game::events::event_at(state, *hit).map(|event| &event.kind),
                    Some(EventKind::Damage {
                        source: origin,
                        target: _np_rules_native::game::events::DamageTarget::Player(B),
                        combat: true, dealt: amount, ..
                    }) if origin.object == Some(source) && *amount == dealt
                ));
            }
            let replay = Game::restore(catalog.clone(), damage_snapshot).unwrap();
            assert_eq!(replay.snapshot(), game.snapshot());
        }
    }
}

fn v6_attachments_catalog() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V6")
        .expect("set the admitted V6 original workload pack");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

#[test]
#[ignore = "requires the admitted V6 Mithril Coat source"]
fn mithril_coat_flash_attaches_only_to_an_announced_controlled_legendary_creature() {
    let catalog = v6_attachments_catalog();
    let mut cards = vec![
        card(&catalog, "Mithril Coat", A, Zone::Hand),
        card(&catalog, "Grizzly Bears", A, Zone::Battlefield),
        card(
            &catalog,
            "Goreclaw, Terror of Qal Sisma",
            A,
            Zone::Battlefield,
        ),
        card(&catalog, "Danitha Capashen, Paragon", B, Zone::Battlefield),
    ];
    cards.extend((0..3).map(|_| card(&catalog, "Plains", A, Zone::Battlefield)));
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), fixture(cards)).unwrap();
    for _ in 0..8 {
        if scheduler::turn(game.snapshot().state()).step == scheduler::Step::BeginningCombat {
            break;
        }
        pass(&mut game);
    }
    assert_eq!(
        scheduler::turn(game.snapshot().state()).step,
        scheduler::Step::BeginningCombat
    );
    for land in objects(game.snapshot().state(), &catalog, "Plains", A) {
        tap_mana(&mut game, land);
    }
    let coat = object(&game, &catalog, "Mithril Coat", A);
    let candidate = object(&game, &catalog, "Goreclaw, Terror of Qal Sisma", A);
    let nonlegendary = object(&game, &catalog, "Grizzly Bears", A);
    let opposing_legend = object(&game, &catalog, "Danitha Capashen, Paragon", B);
    cast(&mut game, coat, None);
    resolve_top(&mut game);
    let source = object(&game, &catalog, "Mithril Coat", A);
    let choose = |game: &Game, object| {
        command(
            game,
            |action| matches!(action, Action::ChooseTriggerTargets { .. }),
            select_target(object),
        )
    };
    for invalid in [nonlegendary, opposing_legend] {
        let before = bytes(&game);
        let rejected = choose(&game, invalid);
        assert_eq!(
            game.submit(&rejected).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(bytes(&game), before);
    }
    let selected = choose(&game, candidate);
    let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    replay.submit(&selected).unwrap();
    game.submit(&selected).unwrap();
    resolve_top(&mut game);
    resolve_top(&mut replay);
    assert_eq!(game.snapshot(), replay.snapshot());
    assert_browser_attachment(&game, source, "bf", Some(candidate));
    let snapshot = game.snapshot();
    for subject in [source, candidate] {
        assert!(
            current_characteristics(snapshot.state(), &catalog, subject)
                .unwrap()
                .unwrap()
                .has_keyword(Keyword::Indestructible)
        );
    }
}

#[test]
#[ignore = "requires the admitted V6 Nettlecyst source"]
fn nettlecyst_seals_germ_entry_before_its_attach_and_still_creates_if_the_source_leaves() {
    use _np_rules_native::game::events::journal;

    let catalog = v6_attachments_catalog();
    for remove_source in [false, true] {
        let mut cards = vec![card(&catalog, "Nettlecyst", A, Zone::Hand)];
        cards.extend((0..3).map(|_| card(&catalog, "Plains", A, Zone::Battlefield)));
        if remove_source {
            cards.push(card(&catalog, "Return to Nature", B, Zone::Hand));
            cards.extend((0..2).map(|_| card(&catalog, "Forest", B, Zone::Battlefield)));
        }
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), fixture(cards)).unwrap();
        for land in objects(game.snapshot().state(), &catalog, "Plains", A) {
            tap_mana(&mut game, land);
        }
        let spell = object(&game, &catalog, "Nettlecyst", A);
        cast(&mut game, spell, None);
        resolve_top(&mut game);
        let equipment = object(&game, &catalog, "Nettlecyst", A);
        if remove_source {
            pass(&mut game);
            assert_eq!(game.decision_owner(), Some(B));
            for forest in objects(game.snapshot().state(), &catalog, "Forest", B) {
                tap_mana(&mut game, forest);
            }
            let removal = object(&game, &catalog, "Return to Nature", B);
            let destroy = command(
                &game,
                |action| matches!(action, Action::Cast { source, .. } if *source == removal),
                vec![
                    ChoiceInput {
                        slot: "mode".into(),
                        values: vec![ChoiceValue::Option {
                            id: "mode_0".into(),
                        }],
                    },
                    ChoiceInput {
                        slot: "mode_0_target_0".into(),
                        values: vec![ChoiceValue::Target {
                            target: Target::Object { object: equipment },
                        }],
                    },
                ],
            );
            game.submit(&destroy).unwrap();
            resolve_top(&mut game);
        }
        let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        resolve_top(&mut game);
        resolve_top(&mut replay);
        let snapshot = game.snapshot();
        assert_eq!(snapshot, replay.snapshot());
        let state = snapshot.state();
        let arrivals: Vec<_> = journal(state)
            .iter()
            .filter_map(|row| match &row.kind {
                EventKind::ZoneChanged {
                    from: None,
                    origin: Zone::Outside,
                    to: Some(object),
                    destination: Zone::Battlefield,
                    entry: Some(facts),
                    details: Some(details),
                } if details.token && facts.subtypes.iter().any(|subtype| subtype == "germ") => {
                    assert_eq!((facts.power, facts.toughness), (Some(0), Some(0)));
                    Some((row.id, *object))
                }
                _ => None,
            })
            .collect();
        let [(arrived, germ)] = *arrivals.as_slice() else {
            panic!("living weapon creates exactly one actual Germ");
        };
        if remove_source {
            assert!(state.object(germ).is_err());
            assert!(!journal(state).iter().any(|row| matches!(
                row.kind,
                EventKind::AttachmentChanged { source, .. } if source == equipment
            )));
        } else {
            assert_browser_attachment(&game, equipment, "bf", Some(germ));
            let effective = current_characteristics(state, &catalog, germ)
                .unwrap()
                .unwrap();
            assert_eq!((effective.power, effective.toughness), (Some(1), Some(1)));
            assert!(journal(state).iter().any(|row| matches!(
                row.kind,
                EventKind::AttachmentChanged { source, target, .. }
                    if source == equipment && target == germ && row.id > arrived
            )));
        }
    }
}

#[test]
#[ignore = "requires the admitted V6 Blackblade Reforged source"]
fn blackblade_rechecks_both_real_equip_prices_and_typed_legendary_recipient() {
    let catalog = v6_attachments_catalog();
    for restricted in [true, false] {
        let mut cards = vec![
            card(&catalog, "Blackblade Reforged", A, Zone::Battlefield),
            card(
                &catalog,
                "Goreclaw, Terror of Qal Sisma",
                A,
                Zone::Battlefield,
            ),
            card(&catalog, "Grizzly Bears", A, Zone::Battlefield),
            card(&catalog, "Danitha Capashen, Paragon", B, Zone::Battlefield),
        ];
        cards.extend((0..7).map(|_| card(&catalog, "Plains", A, Zone::Battlefield)));
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(cards)).unwrap();
        let equipment = object(&game, &catalog, "Blackblade Reforged", A);
        let legend = object(&game, &catalog, "Goreclaw, Terror of Qal Sisma", A);
        let creature = object(&game, &catalog, "Grizzly Bears", A);
        let foreign = object(&game, &catalog, "Danitha Capashen, Paragon", B);
        for land in objects(game.snapshot().state(), &catalog, "Plains", A) {
            tap_mana(&mut game, land);
        }
        let choose = |game: &Game, role: &str, host| {
            command(
                game,
                |action| {
                    matches!(action, Action::Activate { source, ability }
                if *source == equipment && ability.ends_with(role))
                },
                select_target(host),
            )
        };
        let before = bytes(&game);
        for invalid in [
            choose(&game, ":ab2", creature),
            choose(&game, ":ab2", foreign),
        ] {
            assert_eq!(
                game.submit(&invalid).unwrap_err().code,
                ErrorCode::InvalidSelection
            );
            assert_eq!(bytes(&game), before);
        }
        let (role, selected, spend) = if restricted {
            (":ab2", legend, 3)
        } else {
            (":ab3", creature, 7)
        };
        let pay = choose(&game, role, selected);
        game.submit(&pay).unwrap();
        assert_eq!(
            game.observe(Viewer::Seat(A))
                .unwrap()
                .player(A)
                .unwrap()
                .mana[0],
            7 - spend
        );
        resolve_top(&mut game);
        assert_browser_attachment(&game, equipment, "bf", Some(selected));
        let facts = current_characteristics(game.snapshot().state(), &catalog, selected)
            .unwrap()
            .unwrap();
        assert_eq!(facts.power, Some(if restricted { 11 } else { 9 }));
    }
}

#[test]
#[ignore = "requires the admitted V6 Lion Sash source"]
fn lion_sash_reconfigure_preserves_the_same_card_and_its_counters_through_type_loss() {
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::state::AttachmentEffect;

    let catalog = v6_attachments_catalog();
    let mut cards = vec![
        card(&catalog, "Lion Sash", A, Zone::Battlefield),
        card(&catalog, "Grizzly Bears", A, Zone::Battlefield),
        card(&catalog, "Ornithopter", B, Zone::Graveyard),
    ];
    cards.extend((0..5).map(|_| card(&catalog, "Plains", A, Zone::Battlefield)));
    let mut game = Game::from_checked_fixture(catalog.clone(), fixture(cards)).unwrap();
    let sash = object(&game, &catalog, "Lion Sash", A);
    let bearer = object(&game, &catalog, "Grizzly Bears", A);
    let artifact = object(&game, &catalog, "Ornithopter", B);
    let control = game
        .snapshot()
        .state()
        .object(sash)
        .unwrap()
        .control_timestamp;
    let activate = |game: &Game, suffix: &str, selected: Option<ObjectRef>| {
        command(
            game,
            |action| {
                matches!(action, Action::Activate { source, ability }
            if *source == sash && ability.ends_with(suffix))
            },
            selected.map_or_else(Vec::new, select_target),
        )
    };
    assert!(!current(&game).offers.iter().any(|offer| matches!(&offer.action,
        Action::Activate { source, ability } if *source == sash && ability.ends_with("reconfigure-unattach")
    )));
    let lands = objects(game.snapshot().state(), &catalog, "Plains", A);
    for &land in &lands[..2] {
        tap_mana(&mut game, land);
    }
    let attach = activate(&game, "reconfigure-attach", Some(bearer));
    game.submit(&attach).unwrap();
    resolve_top(&mut game);
    let snapshot = game.snapshot();
    let facts = current_characteristics(snapshot.state(), &catalog, sash)
        .unwrap()
        .unwrap();
    assert!(facts.has_type(CardType::Artifact) && !facts.has_type(CardType::Creature));
    assert!(facts.power.is_none());
    assert_eq!(
        current_object_attachment(snapshot.state(), sash)
            .unwrap()
            .unwrap()
            .effect,
        Some(AttachmentEffect::RemoveCreatureType)
    );
    assert_browser_attachment(&game, sash, "bf", Some(bearer));

    tap_mana(&mut game, lands[2]);
    let exile = activate(&game, ":ab1", Some(artifact));
    game.submit(&exile).unwrap();
    resolve_top(&mut game);
    let snapshot = game.snapshot();
    assert_eq!(
        snapshot.state().card(artifact.id).unwrap().zone,
        Zone::Exile
    );
    assert_eq!(
        snapshot.state().object(sash).unwrap().counters.get("+1/+1"),
        Some(&1)
    );
    assert_eq!(
        current_characteristics(snapshot.state(), &catalog, bearer)
            .unwrap()
            .unwrap()
            .power,
        Some(3)
    );

    for &land in &lands[3..] {
        tap_mana(&mut game, land);
    }
    let unattach = activate(&game, "reconfigure-unattach", None);
    let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    restored.submit(&unattach).unwrap();
    game.submit(&unattach).unwrap();
    resolve_top(&mut restored);
    resolve_top(&mut game);
    let snapshot = game.snapshot();
    assert_eq!(snapshot, restored.snapshot());
    assert!(
        current_object_attachment(snapshot.state(), sash)
            .unwrap()
            .is_none()
    );
    let same = snapshot.state().object(sash).unwrap();
    assert_eq!(same.control_timestamp, control);
    assert_eq!(same.counters.get("+1/+1"), Some(&1));
    let facts = current_characteristics(snapshot.state(), &catalog, sash)
        .unwrap()
        .unwrap();
    assert!(facts.has_type(CardType::Creature));
    assert_eq!(facts.power, Some(2));
    assert_eq!(
        current_characteristics(snapshot.state(), &catalog, bearer)
            .unwrap()
            .unwrap()
            .power,
        Some(2)
    );
}

mod v6_attachments_tests {
    use super::{
        A, B, SchedulerEvent, Viewer, assert_browser_attachment, bytes, cast, command, current,
        fixture, pass, resolve_top, select_target, tap_mana,
    };
    use _np_rules_native::game::artifacts::activation_requirements::AttachmentActivation;
    use _np_rules_native::game::artifacts::attachment::PlayerEnchant;
    use _np_rules_native::game::artifacts::trigger::PlayerRelation;
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, AuraEnchant, CardDefinition,
        CardProvenance, CardType, Catalog, ContinuousModifier, ControllerRelation, CounterKind,
        Keyword, LibraryInstruction, ManaColor, ManaCost, ManaOutput, ObjectPredicate, Operation,
        RecipientBinding, TargetRequirement, TokenDefinition, TriggerEvent,
    };
    use _np_rules_native::game::attachments::{
        AttachmentPurpose, AuraEntry, AuraEntryProgress, current_object_attachment,
        prepare_aura_entry, prepare_equipment_attachment, prepare_reconfigure_detach,
    };
    use _np_rules_native::game::events::{
        Cardinality, EventKind, SourceRoster, StepPlayer, Subscription, Timing, ZoneProposal,
        change_permanent_control, journal, move_zone_attached,
    };
    use _np_rules_native::game::layers::{Modifier, current_characteristics};
    use _np_rules_native::game::sba::{self, SbaProgress};
    use _np_rules_native::game::scheduler::{self, Step};
    use _np_rules_native::game::state::{
        AttachmentEffect, AttachmentTarget, Fixture, FixtureCard, FixturePlayer, GameConfig,
        ObjectKind, ObjectRef, SeatId, Snapshot, State, Zone,
    };
    use _np_rules_native::game::wire::{
        Action, ChoiceInput, ChoiceValue, ErrorCode, Target,
    };
    use _np_rules_native::game::Game;
    use ring::digest::{SHA256, digest};
    use serde_json::{Value, json};
    use std::fmt::Write as _;
    use std::sync::Arc;

    fn pin64() -> String {
        "c".repeat(64)
    }

    fn uuid(n: u32) -> String {
        format!("80000000-0000-4000-8000-{n:012x}")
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

    fn generic_mana(generic: u16) -> ManaCost {
        ManaCost {
            generic,
            colored: [0; 6],
        }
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

    fn equip_target_predicate() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }
    }

    fn is_ordinary_equip(ability: &AbilityDefinition) -> bool {
        matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.timing == ActivationTiming::Sorcery
                && activation.access == ActivationAccess::BattlefieldController
                && activation.result == ActivationResult::Stack
                && !activation.cost.tap_source
                && !activation.cost.sacrifice_source
                && activation.requirements.is_empty()
                && activation.spend_restriction.is_none())
            && ability.targets
                == [TargetRequirement::Object {
                    predicate: equip_target_predicate(),
                }]
            && matches!(
                ability.instructions.as_slice(),
                [Operation::AttachSource { target: 0 }]
            )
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

    fn build_v6_catalog(cards: &[CardDefinition], tokens: &[TokenDefinition]) -> Arc<Catalog> {
        let mut signed_tokens = Vec::with_capacity(tokens.len());
        for token in tokens {
            let mut val = serde_json::to_value(token).unwrap();
            if token.definition_sha256.is_empty() {
                val["definition_sha256"] = sha256_canonical(&val, Some("definition_sha256")).into();
            }
            signed_tokens.push(val);
        }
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
            "token_definitions": signed_tokens,
        });
        let mut card_slots = Vec::with_capacity(cards.len());
        for (card, raw_card) in cards.iter().zip(pack["cards"].as_array().unwrap()) {
            let mut slots = Vec::new();
            for (ability, raw_ability) in card
                .abilities
                .iter()
                .zip(raw_card["abilities"].as_array().unwrap())
            {
                let scry = ability.instructions.iter().any(op_has_scry)
                    || ability
                        .modes
                        .iter()
                        .any(|m| m.instructions.iter().any(op_has_scry));
                let cycling = matches!(
                    &ability.kind,
                    AbilityKind::Activated { activation }
                        if activation.access == ActivationAccess::CyclingHand
                );
                let grants_equipment = matches!(
                    &ability.kind,
                    AbilityKind::Continuous { modifier }
                        if matches!(modifier.recipients, RecipientBinding::EnchantedEquipmentBearer { .. })
                );
                let source_line = if grants_equipment {
                    ability.id.strip_prefix(&format!("{}:static:front:n", card.id))
                        .expect("granted Equipment effect has a printed parent")
                        .parse::<u32>().unwrap()
                } else {
                    1
                };
                slots.push(json!({
                    "key": ability.id,
                    "face_id": "front",
                    "source_line": source_line,
                    "representation": {
                        "kind": "ability",
                        "keywords": [],
                        "equip": false,
                        "scry": scry,
                        "cycling": cycling,
                        "wire_sha256": sha256_canonical(raw_ability, None),
                    },
                }));
                if grants_equipment {
                    let modifier = raw_ability.pointer("/kind/modifier").unwrap();
                    slots.push(json!({
                        "key": format!("{}:static:granted:front:n{source_line}", card.id),
                        "face_id": "front",
                        "source_line": source_line,
                        "representation": {
                            "kind": "enchanted_equipment_static",
                            "parent": ability.id,
                            "wire_sha256": sha256_canonical(modifier, None),
                        },
                    }));
                }
            }
            let has_equip = card.abilities.iter().any(is_ordinary_equip);
            if !card.keywords.is_empty() || has_equip {
                slots.push(json!({
                    "key": format!("{}:printed:front", card.id),
                    "face_id": "front",
                    "source_line": 1,
                    "representation": {
                        "kind": "printed_keywords",
                        "keywords": card.keywords,
                        "equip": has_equip,
                    },
                }));
            }
            if let Some(enchant) = &card.aura_enchant {
                slots.push(json!({
                    "key": enchant.ability,
                    "face_id": "front",
                    "source_line": 1,
                    "representation": { "kind": "aura_enchant" },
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
            mana_cost: Some(generic_mana(1)),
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

    fn land_def(n: u32, name: &str, subtype: &str, color: ManaColor) -> CardDefinition {
        let mut c = base_card(uuid(n), name, vec![CardType::Land]);
        c.basic = true;
        c.mana_cost = None;
        c.subtypes = vec![subtype.into()];
        c.color_identity = vec![color];
        let mut bundle = [0u32; 6];
        bundle[color.index()] = 1;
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
                    result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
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

    fn obj(game: &Game, def: &CardDefinition, seat: SeatId) -> ObjectRef {
        game.snapshot()
            .state()
            .cards()
            .find(|c| c.definition == def.id && c.controller == seat)
            .unwrap()
            .reference()
    }

    fn restore_eq(catalog: Arc<Catalog>, game: &Game) {
        let snap: Snapshot = serde_json::from_slice(&bytes(game)).unwrap();
        let restored = Game::restore(catalog, snap).unwrap();
        assert_eq!(bytes(&restored), bytes(game));
    }

    fn equip_ab(id: &str, generic: u16) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Sorcery,
                    cost: ActivationCost {
                        mana: generic_mana(generic),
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
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: vec![TargetRequirement::Object {
                predicate: equip_target_predicate(),
            }],
            instructions: vec![Operation::AttachSource { target: 0 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn attached_boost(id: &str, power: i32, toughness: i32) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::Continuous {
                modifier: ContinuousModifier {
                    recipients: RecipientBinding::AttachedObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power,
                        toughness,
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
        }
    }

    fn aura_card(
        n: u32,
        name: &str,
        predicate: Option<ObjectPredicate>,
        player: Option<PlayerEnchant>,
        extra: Vec<AbilityDefinition>,
    ) -> CardDefinition {
        let mut aura = base_card(uuid(n), name, vec![CardType::Enchantment]);
        aura.subtypes = vec!["aura".into()];
        let enchant = AuraEnchant {
            ability: format!("{}:static:front:n1", aura.id),
            predicate,
            player,
        };
        let target = enchant.target_requirement();
        aura.aura_enchant = Some(enchant);
        aura.abilities
            .push(spell_ab(&format!("{}:spell:front", aura.id), vec![target], vec![]));
        aura.abilities.extend(extra);
        aura
    }

    #[test]
    fn v6_enchant_forest_targets_only_forest_and_replays() {
        let forest = land_def(1, "Forest", "forest", ManaColor::Green);
        let island = land_def(2, "Island", "island", ManaColor::Blue);
        let bear = creature_def(3, "Bear", 2, 2);
        let aura = aura_card(
            4,
            "Forest Aura",
            Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                subtypes_any: vec!["forest".into()],
                controller: ControllerRelation::Any,
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            None,
            vec![],
        );
        let catalog = build_v6_catalog(&[forest.clone(), island.clone(), bear.clone(), aura.clone()], &[]);
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fc(&aura, A, Zone::Hand),
                fc(&forest, A, Zone::Battlefield),
                fc(&island, B, Zone::Battlefield),
                fc(&bear, B, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let aura_ref = obj(&game, &aura, A);
        let forest_ref = obj(&game, &forest, A);
        let island_ref = obj(&game, &island, B);
        let bear_ref = obj(&game, &bear, B);
        tap_mana(&mut game, forest_ref);

        for invalid in [island_ref, bear_ref] {
            let bad = command(
                &game,
                |a| matches!(a, Action::Cast { source, .. } if *source == aura_ref),
                select_target(invalid),
            );
            let before = bytes(&game);
            assert_eq!(
                game.submit(&bad).unwrap_err().code,
                ErrorCode::InvalidSelection
            );
            assert_eq!(bytes(&game), before);
        }
        cast(&mut game, aura_ref, Some(forest_ref));
        resolve_top(&mut game);
        let attached = obj(&game, &aura, A);
        assert_eq!(
            game.snapshot().state().object(attached).unwrap().attached_to,
            Some(AttachmentTarget::Object(forest_ref))
        );
        assert_browser_attachment(&game, attached, "bf", Some(forest_ref));
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_enchant_player_attaches_emits_event_and_replays() {
        let plains = land_def(10, "Plains", "plains", ManaColor::White);
        let bear = creature_def(11, "Bear", 2, 2);
        let curse = aura_card(12, "Player Curse", None, Some(PlayerEnchant::Any), vec![]);
        let catalog = build_v6_catalog(&[plains.clone(), bear.clone(), curse.clone()], &[]);
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fc(&curse, A, Zone::Hand),
                fc(&plains, A, Zone::Battlefield),
                fc(&bear, B, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let curse_ref = obj(&game, &curse, A);
        let plains_ref = obj(&game, &plains, A);
        let bear_ref = obj(&game, &bear, B);
        tap_mana(&mut game, plains_ref);

        let bad = command(
            &game,
            |a| matches!(a, Action::Cast { source, .. } if *source == curse_ref),
            select_target(bear_ref),
        );
        let before = bytes(&game);
        assert_eq!(
            game.submit(&bad).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(bytes(&game), before);

        let legal = command(
            &game,
            |a| matches!(a, Action::Cast { source, .. } if *source == curse_ref),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        game.submit(&legal).unwrap();
        resolve_top(&mut game);
        let attached = obj(&game, &curse, A);
        let snap = game.snapshot();
        assert_eq!(
            snap.state().object(attached).unwrap().attached_to,
            Some(AttachmentTarget::Player(B))
        );
        assert!(
            snap.state()
                .player(B)
                .unwrap()
                .attachments()
                .contains(&attached)
        );
        assert!(journal(snap.state()).iter().any(|e| matches!(
            e.kind,
            EventKind::PlayerAttachmentChanged { source, target: B, previous: None }
                if source == attached
        )));
        restore_eq(catalog, &game);
    }

    #[test]
    fn aura_granted_equipment_bonus_follows_reattachment_and_ends_on_departure() {
        let plains = land_def(1220, "Plains", "plains", ManaColor::White);
        let first = creature_def(1221, "First wearer", 2, 2);
        let second = creature_def(1222, "Second wearer", 2, 2);
        let mut sword = base_card(uuid(1223), "Equipment", vec![CardType::Artifact]);
        sword.subtypes = vec!["equipment".into()];
        sword.abilities = vec![
            spell_ab(&format!("{}:spell:front", sword.id), vec![], vec![]),
            equip_ab(&format!("{}:equip:0", sword.id), 0),
        ];
        let creature = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
        };
        let mut grant = attached_boost(&format!("{}:static:front:n2", uuid(1224)), 1, 1);
        let AbilityKind::Continuous { modifier } = &mut grant.kind else { unreachable!() };
        modifier.recipients = RecipientBinding::EnchantedEquipmentBearer { predicate: creature };
        modifier.modifier.keywords = vec![Keyword::Trample];
        let aura = aura_card(
            1224,
            "Equipment Aura",
            Some(ObjectPredicate { zones: vec![Zone::Battlefield], exclude_source: true, ..Default::default() }),
            None,
            vec![grant],
        );
        let mut bounce = base_card(uuid(1225), "Bounce", vec![CardType::Instant]);
        bounce.abilities = vec![spell_ab(
            &format!("{}:spell:front", bounce.id),
            vec![TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], ..Default::default()
            }}],
            vec![Operation::ReturnToHand { target: 0 }],
        )];
        let catalog = build_v6_catalog(&[
            plains.clone(), first.clone(), second.clone(), sword.clone(), aura.clone(), bounce.clone(),
        ], &[]);
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(vec![
            fc(&plains, A, Zone::Battlefield),
            fc(&plains, A, Zone::Battlefield),
            fc(&first, A, Zone::Battlefield),
            fc(&second, A, Zone::Battlefield),
            fc(&sword, A, Zone::Battlefield),
            fc(&aura, A, Zone::Hand),
            fc(&bounce, A, Zone::Hand),
        ])).unwrap();
        let sword_ref = obj(&game, &sword, A);
        let a = obj(&game, &first, A);
        let b = obj(&game, &second, A);
        let lands: Vec<_> = game.snapshot().state().cards().filter(|card| card.definition == plains.id)
            .map(|card| card.reference()).collect();
        let equip = |game: &mut Game, wearer| {
            let action = command(game, |action| matches!(action, Action::Activate {
                source, ..
            } if *source == sword_ref), select_target(wearer));
            game.submit(&action).unwrap();
            resolve_top(game);
        };
        let assert_facts = |game: &Game, creature, power, trample| {
            let facts = current_characteristics(game.snapshot().state(), &catalog, creature).unwrap().unwrap();
            assert_eq!((facts.power, facts.toughness, facts.keywords.contains(&Keyword::Trample)),
                (Some(power), Some(power), trample));
        };
        equip(&mut game, a);
        assert_facts(&game, a, 2, false);
        tap_mana(&mut game, lands[0]);
        let aura_hand = obj(&game, &aura, A);
        cast(&mut game, aura_hand, Some(sword_ref));
        resolve_top(&mut game);
        assert_facts(&game, a, 3, true);
        assert_facts(&game, b, 2, false);
        equip(&mut game, b);
        assert_facts(&game, a, 2, false);
        assert_facts(&game, b, 3, true);
        restore_eq(catalog.clone(), &game);

        tap_mana(&mut game, lands[1]);
        let aura_on_sword = obj(&game, &aura, A);
        let bounce_hand = obj(&game, &bounce, A);
        cast(&mut game, bounce_hand, Some(aura_on_sword));
        resolve_top(&mut game);
        assert_facts(&game, b, 2, false);
        assert_eq!(current_object_attachment(game.snapshot().state(), sword_ref).unwrap().unwrap().recipient, b);
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_equipment_attach_reattach_and_control_change_rules() {
        let plains = land_def(20, "Plains", "plains", ManaColor::White);
        let bear_a = creature_def(21, "Bear A", 2, 2);
        let bear_a2 = creature_def(22, "Bear A2", 2, 2);
        let bear_b = creature_def(23, "Bear B", 2, 2);
        let mut sword = base_card(uuid(24), "Test Sword", vec![CardType::Artifact]);
        sword.subtypes = vec!["equipment".into()];
        sword.abilities = vec![
            spell_ab(&format!("{}:spell:front", sword.id), vec![], vec![]),
            equip_ab(&format!("{}:equip:0", sword.id), 1),
            attached_boost(&format!("{}:static:boost", sword.id), 2, 0),
        ];
        let own_aura = aura_card(
            25,
            "Own Creature Aura",
            Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController,
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            None,
            vec![],
        );
        let catalog = build_v6_catalog(
            &[
                plains.clone(),
                bear_a.clone(),
                bear_a2.clone(),
                bear_b.clone(),
                sword.clone(),
                own_aura.clone(),
            ],
            &[],
        );
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fc(&sword, A, Zone::Battlefield),
                fc(&bear_a, A, Zone::Battlefield),
                fc(&bear_a2, A, Zone::Battlefield),
                fc(&bear_b, B, Zone::Battlefield),
                fc(&plains, A, Zone::Battlefield),
                fc(&plains, A, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let sword_ref = obj(&game, &sword, A);
        let a1 = obj(&game, &bear_a, A);
        let a2 = obj(&game, &bear_a2, A);
        let b1 = obj(&game, &bear_b, B);
        let lands: Vec<ObjectRef> = game
            .snapshot()
            .state()
            .cards()
            .filter(|c| c.definition == plains.id && c.controller == A)
            .map(|c| c.reference())
            .collect();

        tap_mana(&mut game, lands[0]);
        let bad = command(
            &game,
            |a| matches!(a, Action::Activate { source, .. } if *source == sword_ref),
            select_target(b1),
        );
        let before = bytes(&game);
        assert_eq!(
            game.submit(&bad).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(bytes(&game), before);

        let eq1 = command(
            &game,
            |a| matches!(a, Action::Activate { source, .. } if *source == sword_ref),
            select_target(a1),
        );
        game.submit(&eq1).unwrap();
        resolve_top(&mut game);
        let stamp1 = current_object_attachment(game.snapshot().state(), sword_ref)
            .unwrap()
            .unwrap()
            .timestamp
            .unwrap();
        assert_eq!(
            current_characteristics(game.snapshot().state(), &catalog, a1)
                .unwrap()
                .unwrap()
                .power,
            Some(4)
        );

        tap_mana(&mut game, lands[1]);
        let eq2 = command(
            &game,
            |a| matches!(a, Action::Activate { source, .. } if *source == sword_ref),
            select_target(a2),
        );
        game.submit(&eq2).unwrap();
        resolve_top(&mut game);
        let stamp2 = current_object_attachment(game.snapshot().state(), sword_ref)
            .unwrap()
            .unwrap()
            .timestamp
            .unwrap();
        assert!(stamp2 > stamp1);
        assert_eq!(
            current_characteristics(game.snapshot().state(), &catalog, a1)
                .unwrap()
                .unwrap()
                .power,
            Some(2)
        );
        assert_eq!(
            current_characteristics(game.snapshot().state(), &catalog, a2)
                .unwrap()
                .unwrap()
                .power,
            Some(4)
        );

        // CR 301.5d: changing control of Equipment keeps it attached to A's creature.
        let mut state: State = game.snapshot().restore(&catalog).unwrap();
        change_permanent_control(&mut state, sword_ref, B).unwrap();
        assert_eq!(
            sba::prepare(&catalog, &state, &[A, B]).unwrap(),
            SbaProgress::Stable
        );
        assert_eq!(
            state.object(sword_ref).unwrap().attached_to,
            Some(AttachmentTarget::Object(a2))
        );

        // Contrast: Aura with controller: ContextController drops on control change via SBA.
        let mut aura_state = State::from_fixture(
            &catalog,
            fixture(vec![
                fc(&own_aura, A, Zone::Graveyard),
                fc(&bear_a, A, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let aura_ref = aura_state
            .cards()
            .find(|c| c.definition == own_aura.id)
            .unwrap()
            .reference();
        let host_ref = aura_state
            .cards()
            .find(|c| c.definition == bear_a.id)
            .unwrap()
            .reference();
        let enchant = catalog.card(&own_aura.id).unwrap().aura_enchant.as_ref().unwrap();
        let AuraEntryProgress::Attach(prepared) =
            prepare_aura_entry(&aura_state, &catalog, enchant, aura_ref, A, AuraEntry::EffectRecipient(host_ref)).unwrap()
        else {
            panic!("expected immediate attach");
        };
        let proposal =
            ZoneProposal::for_object(&aura_state, aura_ref, Zone::Battlefield, Some(A)).unwrap();
        let arrival = move_zone_attached(
            &mut aura_state,
            &catalog,
            proposal,
            enchant,
            prepared,
        )
        .unwrap();
        change_permanent_control(&mut aura_state, arrival.object, B).unwrap();
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &aura_state, &[A, B]).unwrap() else {
            panic!("expected SBA to remove illegal aura after control change");
        };
        sba::commit(&catalog, &mut aura_state, plan).unwrap();
        assert_eq!(
            aura_state.card(aura_ref.id).unwrap().zone,
            Zone::Graveyard
        );
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_reconfigure_attach_and_detach_via_shared_apis() {
        let plains = land_def(30, "Plains", "plains", ManaColor::White);
        let bear = creature_def(31, "Bear", 2, 2);
        let mut reconf = base_card(
            uuid(32),
            "Reconfigure Witness",
            vec![CardType::Artifact, CardType::Creature],
        );
        reconf.subtypes = vec!["equipment".into()];
        reconf.power = Some(1);
        reconf.toughness = Some(1);
        let attach_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            },
        };
        reconf.abilities = vec![
            spell_ab(&format!("{}:spell:front", reconf.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:reconfigure-attach", reconf.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: generic_mana(1),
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
                            attachment: Some(AttachmentActivation::ReconfigureAttach),
                            ..ActivationRequirements::default()
                        },
                    },
                },
                targets: vec![attach_target.clone()],
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{}:reconfigure-unattach", reconf.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: generic_mana(1),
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
                            attachment: Some(AttachmentActivation::ReconfigureUnattach),
                            ..ActivationRequirements::default()
                        },
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::ModifySource {
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: vec![Keyword::Haste],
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
            attached_boost(&format!("{}:static:boost", reconf.id), 1, 1),
        ];
        let catalog = build_v6_catalog(&[plains.clone(), bear.clone(), reconf.clone()], &[]);
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fc(&reconf, A, Zone::Battlefield),
                fc(&bear, A, Zone::Battlefield),
                fc(&bear, B, Zone::Battlefield),
                fc(&plains, A, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let src = obj(&game, &reconf, A);
        let a_bear = obj(&game, &bear, A);
        let b_bear = obj(&game, &bear, B);
        let land = obj(&game, &plains, A);

        // Pre-attach checks: self and opponent rejected; controlled creature returns RemoveCreatureType.
        let purpose = AttachmentPurpose::ReconfigureAttach {
            activator: A,
            requirement: &attach_target,
        };
        let state = game.snapshot().restore(&catalog).unwrap();
        assert!(prepare_equipment_attachment(&state, &catalog, src, src, purpose).unwrap().is_none());
        assert!(prepare_equipment_attachment(&state, &catalog, src, b_bear, purpose).unwrap().is_none());
        assert!(prepare_reconfigure_detach(&state, src).unwrap().is_none());
        let prepared = prepare_equipment_attachment(&state, &catalog, src, a_bear, purpose)
            .unwrap()
            .expect("reconfigure attach legal");
        assert_eq!(prepared.effect, Some(AttachmentEffect::RemoveCreatureType));

        tap_mana(&mut game, land);
        let attach = command(
            &game,
            |a| matches!(a, Action::Activate { source, ability } if *source == src && ability.ends_with("reconfigure-attach")),
            select_target(a_bear),
        );
        game.submit(&attach).unwrap();
        resolve_top(&mut game);
        let snap = game.snapshot();
        let facts = current_characteristics(snap.state(), &catalog, src)
            .unwrap()
            .unwrap();
        assert!(facts.has_type(CardType::Artifact) && !facts.has_type(CardType::Creature));
        assert!(facts.power.is_none());
        assert_eq!(
            current_characteristics(snap.state(), &catalog, a_bear)
                .unwrap()
                .unwrap()
                .power,
            Some(3)
        );
        assert!(prepare_reconfigure_detach(snap.state(), src).unwrap().is_some());
        assert_browser_attachment(&game, src, "bf", Some(a_bear));
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_living_weapon_creates_germ_and_attaches_source() {
        let plains = land_def(40, "Plains", "plains", ManaColor::White);
        let mut lw = base_card(uuid(41), "Living Weapon Witness", vec![CardType::Artifact]);
        lw.subtypes = vec!["equipment".into()];
        let etb_id = format!("{}:etb:front", lw.id);
        let germ_id = format!("token:{etb_id}:0");
        lw.abilities = vec![
            spell_ab(&format!("{}:spell:front", lw.id), vec![], vec![]),
            AbilityDefinition {
                id: etb_id.clone(),
                kind: AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield,
                },
                targets: Vec::new(),
                instructions: vec![Operation::CreateTokenThenAttachSource {
                    token: germ_id.clone(),
                }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            equip_ab(&format!("{}:equip:0", lw.id), 2),
            attached_boost(&format!("{}:static:boost", lw.id), 1, 1),
        ];
        let germ = TokenDefinition {
            id: germ_id.clone(),
            parent_card: lw.id.clone(),
            parent_ability: etb_id,
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Germ Token".into(),
            card_types: vec![CardType::Artifact, CardType::Creature],
            subtypes: vec!["germ".into()],
            colors: vec![ManaColor::Black],
            power: Some(0),
            toughness: Some(0),
            keywords: Vec::new(),
            abilities: Vec::new(),
            legendary: false,
        };
        let catalog = build_v6_catalog(&[plains.clone(), lw.clone()], &[germ]);
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fc(&lw, A, Zone::Hand),
                fc(&plains, A, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let land = obj(&game, &plains, A);
        let lw_ref = obj(&game, &lw, A);
        tap_mana(&mut game, land);
        cast(&mut game, lw_ref, None);
        resolve_top(&mut game); // Equipment enters; ETB goes on stack.
        resolve_top(&mut game); // Living Weapon creates Germ and attaches.
        let snap = game.snapshot();
        let eq = obj(&game, &lw, A);
        let germ_obj = snap
            .state()
            .cards()
            .find(|c| c.kind == ObjectKind::Token && c.zone == Zone::Battlefield && c.owner == A)
            .expect("living weapon created a Germ token")
            .reference();
        assert_browser_attachment(&game, eq, "bf", Some(germ_obj));
        assert_eq!(
            current_characteristics(snap.state(), &catalog, germ_obj)
                .unwrap()
                .unwrap()
                .power,
            Some(1)
        );
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_umbra_armor_saves_host_and_destroys_only_aura() {
        let plains = land_def(50, "Plains", "plains", ManaColor::White);
        let bear = creature_def(51, "Bear", 2, 2);
        let umbra = aura_card(
            52,
            "Umbra Witness",
            Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller: ControllerRelation::Any,
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            None,
            vec![
                AbilityDefinition {
                    id: format!("{}:static:front:umbra", uuid(52)),
                    kind: AbilityKind::UmbraArmor,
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
                attached_boost(&format!("{}:static:boost", uuid(52)), 1, 1),
            ],
        );
        let mut destroy = base_card(uuid(53), "Destroy Witness", vec![CardType::Sorcery]);
        destroy.abilities.push(spell_ab(
            &format!("{}:spell:front", destroy.id),
            vec![TargetRequirement::Creature],
            vec![Operation::Destroy { target: 0 }],
        ));
        let catalog = build_v6_catalog(
            &[plains.clone(), bear.clone(), umbra.clone(), destroy.clone()],
            &[],
        );
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fc(&umbra, A, Zone::Hand),
                fc(&destroy, A, Zone::Hand),
                fc(&bear, A, Zone::Battlefield),
                fc(&plains, A, Zone::Battlefield),
                fc(&plains, A, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let lands: Vec<ObjectRef> = game
            .snapshot()
            .state()
            .cards()
            .filter(|c| c.definition == plains.id && c.controller == A)
            .map(|c| c.reference())
            .collect();
        let aura_ref = obj(&game, &umbra, A);
        let bear_ref = obj(&game, &bear, A);
        let destroy_ref = obj(&game, &destroy, A);

        tap_mana(&mut game, lands[0]);
        cast(&mut game, aura_ref, Some(bear_ref));
        resolve_top(&mut game);
        let attached = obj(&game, &umbra, A);
        assert_eq!(
            current_characteristics(game.snapshot().state(), &catalog, bear_ref)
                .unwrap()
                .unwrap()
                .power,
            Some(3)
        );

        tap_mana(&mut game, lands[1]);
        cast(&mut game, destroy_ref, Some(bear_ref));
        resolve_top(&mut game);
        let snap = game.snapshot();
        assert_eq!(snap.state().card(bear_ref.id).unwrap().zone, Zone::Battlefield);
        assert_eq!(snap.state().card(attached.id).unwrap().zone, Zone::Graveyard);
        assert!(snap.state().card(attached.id).unwrap().attached_to.is_none());
        assert!(journal(snap.state()).iter().any(|e| matches!(
            e.kind,
            EventKind::UmbraArmorApplied { subject, aura, .. }
                if subject == bear_ref && aura == attached
        )));
        restore_eq(catalog, &game);
    }

    #[test]
    fn controlled_attachment_activation_moves_only_the_two_announced_objects() {
        let plains = land_def(81, "Plains", "plains", ManaColor::White);
        let bear = creature_def(82, "Bear", 2, 2);
        let recipient = creature_def(83, "Recipient", 3, 3);
        let mut gear = base_card(uuid(84), "Equipment", vec![CardType::Artifact]);
        gear.subtypes = vec!["equipment".into()];
        gear.abilities = vec![spell_ab(&format!("{}:spell:front", gear.id), vec![], vec![])];
        let aura = aura_card(85, "Creature Aura", Some(ObjectPredicate {
            zones: vec![Zone::Battlefield], controller:ControllerRelation::Any,
            types_all:vec![CardType::Creature], exclude_source:true, ..Default::default()
        }), None, vec![]);
        let mut source = base_card(uuid(86), "Attachment source", vec![CardType::Artifact]);
        let ability_id = format!("{}:ability:ab1", source.id);
        let mut action = equip_ab(&ability_id, 0);
        let AbilityKind::Activated { activation } = &mut action.kind else { unreachable!() };
        activation.timing = ActivationTiming::Priority;
        let group = |types_any, subtypes_any| TargetRequirement::Object {
            predicate:ObjectPredicate { zones:vec![Zone::Battlefield],
                controller:ControllerRelation::ContextController, types_any, subtypes_any,
                ..Default::default()
            },
        };
        action.targets = vec![
            group(vec![], vec!["aura".into(),"equipment".into()]),
            group(vec![CardType::Creature], vec![]),
        ];
        action.instructions = vec![Operation::AttachTargetAuraOrEquipment];
        source.abilities = vec![spell_ab(&format!("{}:spell:front", source.id), vec![], vec![]), action];
        let catalog = build_v6_catalog(&[plains.clone(), bear.clone(), recipient.clone(), gear.clone(),
            aura.clone(), source.clone()], &[]);
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(vec![
            fc(&plains, A, Zone::Battlefield), fc(&bear,A,Zone::Battlefield),
            fc(&bear,B,Zone::Battlefield), fc(&recipient,A,Zone::Battlefield),
            fc(&gear,A,Zone::Battlefield), fc(&aura,A,Zone::Hand), fc(&source,A,Zone::Battlefield),
        ])).unwrap();
        let land = obj(&game, &plains, A);
        let holder = obj(&game, &bear, A);
        let opponent = obj(&game, &bear, B);
        let new_holder = obj(&game, &recipient, A);
        let attachment_source = obj(&game, &source, A);
        let aura_hand = obj(&game, &aura, A);
        tap_mana(&mut game, land);
        cast(&mut game, aura_hand, Some(holder));
        resolve_top(&mut game);
        let aura_ref = obj(&game, &aura, A);
        let gear_ref = obj(&game, &gear, A);
        let issue = |game: &Game, attachment, receiver| {
            let mut choices = select_target(attachment);
            let mut target = select_target(receiver).remove(0);
            target.slot = "target_1".into();
            choices.push(target);
            command(game, |action| matches!(action, Action::Activate { source, ability, .. }
                if *source == attachment_source && *ability == ability_id), choices)
        };
        let bad = issue(&game, aura_ref, opponent);
        assert!(game.submit(&bad).is_err());
        let move_aura = issue(&game, aura_ref, new_holder);
        game.submit(&move_aura).unwrap();
        resolve_top(&mut game);
        let snap = game.snapshot();
        assert_eq!(snap.state().card(aura_ref.id).unwrap().attached_to, Some(AttachmentTarget::Object(new_holder)));
        assert!(snap.state().card(gear_ref.id).unwrap().attached_to.is_none());
        let move_gear = issue(&game, gear_ref, holder);
        game.submit(&move_gear).unwrap();
        resolve_top(&mut game);
        let snap = game.snapshot();
        assert_eq!(snap.state().card(gear_ref.id).unwrap().attached_to, Some(AttachmentTarget::Object(holder)));
        assert_eq!(snap.state().card(aura_ref.id).unwrap().attached_to, Some(AttachmentTarget::Object(new_holder)));
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_ardenn_controlled_attachment_set_moves_subset_and_replays() {
        let plains = land_def(59, "Plains", "plains", ManaColor::White);
        let bear = creature_def(60, "Bear", 2, 2);
        let mut sword = base_card(uuid(61), "Sword", vec![CardType::Artifact]);
        sword.subtypes = vec!["equipment".into()];
        sword.abilities = vec![
            spell_ab(&format!("{}:spell:front", sword.id), vec![], vec![]),
            equip_ab(&format!("{}:equip:0", sword.id), 1),
            attached_boost(&format!("{}:static:boost", sword.id), 2, 0),
        ];
        let aura = aura_card(
            62,
            "Aura",
            Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller: ControllerRelation::Any,
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            None,
            vec![attached_boost(&format!("{}:static:boost", uuid(62)), 0, 1)],
        );
        let mut ardenn = creature_def(63, "Ardenn Witness", 2, 2);
        ardenn.abilities.push(AbilityDefinition {
            id: format!("{}:trig:combat", ardenn.id),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::BeginningCombat,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            targets: vec![TargetRequirement::PermanentOrPlayer],
            instructions: vec![Operation::ControlledAttachmentSet { target: 0 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let catalog = build_v6_catalog(
            &[
                plains.clone(),
                bear.clone(),
                sword.clone(),
                aura.clone(),
                ardenn.clone(),
            ],
            &[],
        );
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fc(&plains, A, Zone::Battlefield),
                fc(&ardenn, A, Zone::Battlefield),
                fc(&sword, A, Zone::Battlefield),
                fc(&aura, A, Zone::Hand),
                fc(&bear, A, Zone::Battlefield),
                fc(&bear, B, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let land = obj(&game, &plains, A);
        let sword_ref = obj(&game, &sword, A);
        let aura_hand = obj(&game, &aura, A);
        let a_bear = obj(&game, &bear, A);
        let b_bear = obj(&game, &bear, B);

        // Cast and resolve the Aura onto A's Bear so it survives SBA into BeginningCombat.
        tap_mana(&mut game, land);
        cast(&mut game, aura_hand, Some(a_bear));
        resolve_top(&mut game);
        let aura_ref = obj(&game, &aura, A);

        for _ in 0..8 {
            if scheduler::turn(game.snapshot().state()).step == Step::BeginningCombat {
                break;
            }
            pass(&mut game);
        }
        assert_eq!(
            scheduler::turn(game.snapshot().state()).step,
            Step::BeginningCombat
        );
        let target_cmd = command(
            &game,
            |a| matches!(a, Action::ChooseTriggerTargets { .. }),
            select_target(b_bear),
        );
        game.submit(&target_cmd).unwrap();
        // Resolve trigger until selection_cards prompt opens.
        for _ in 0..4 {
            if current(&game)
                .offers
                .iter()
                .any(|o| o.choices.iter().any(|s| s.id == "selection_cards"))
            {
                break;
            }
            pass(&mut game);
        }
        let choose_both = command(
            &game,
            |a| *a == Action::Choose,
            vec![ChoiceInput {
                slot: "selection_cards".into(),
                values: vec![
                    ChoiceValue::Target {
                        target: Target::Object { object: sword_ref },
                    },
                    ChoiceValue::Target {
                        target: Target::Object { object: aura_ref },
                    },
                ],
            }],
        );
        game.submit(&choose_both).unwrap();
        assert_browser_attachment(&game, sword_ref, "bf", Some(b_bear));
        assert_browser_attachment(&game, aura_ref, "bf", Some(b_bear));
        let facts = current_characteristics(game.snapshot().state(), &catalog, b_bear)
            .unwrap()
            .unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(4), Some(3)));
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_sweep2_unattach_source_operation_validation_and_serde() {
        let op = Operation::UnattachSource;
        assert!(op.is_attachment_op());
        assert_eq!(op.target_slot(), None);
        assert!(op.target_slots().is_empty());
        assert!(op.token_creation_options().is_none());
        let wire = serde_json::to_value(&op).unwrap();
        assert_eq!(wire, serde_json::json!({ "op": "unattach_source" }));
        assert_eq!(serde_json::from_value::<Operation>(wire).unwrap(), op);
    }

    #[test]
    fn v6_aura_detaches_to_graveyard_on_illegal_enchant_after_control_change() {
        let plains = land_def(70, "Plains", "plains", ManaColor::White);
        let bear = creature_def(71, "Bear", 2, 2);
        let own_aura = aura_card(
            72,
            "Own Aura",
            Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController,
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            None,
            vec![attached_boost(&format!("{}:static:boost", uuid(72)), 2, 0)],
        );
        let catalog = build_v6_catalog(&[plains.clone(), bear.clone(), own_aura.clone()], &[]);
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fc(&own_aura, A, Zone::Hand),
                fc(&bear, A, Zone::Battlefield),
                fc(&plains, A, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let land = obj(&game, &plains, A);
        let a_bear = obj(&game, &bear, A);
        let aura_hand = obj(&game, &own_aura, A);
        tap_mana(&mut game, land);
        cast(&mut game, aura_hand, Some(a_bear));
        resolve_top(&mut game);
        let attached = obj(&game, &own_aura, A);
        let snap = game.snapshot();
        let live = snap.state().object(attached).unwrap();
        assert_eq!(live.attached_to, Some(AttachmentTarget::Object(a_bear)));
        assert!(
            snap.state()
                .object(a_bear)
                .unwrap()
                .attachments
                .contains(&attached)
        );
        assert!(live.attachment_timestamp.is_some());
        assert_eq!(
            current_characteristics(snap.state(), &catalog, a_bear)
                .unwrap()
                .unwrap()
                .power,
            Some(4)
        );

        let mut state: State = snap.restore(&catalog).unwrap();
        assert_eq!(
            sba::prepare(&catalog, &state, &[A, B]).unwrap(),
            SbaProgress::Stable
        );
        change_permanent_control(&mut state, attached, B).unwrap();
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &state, &[A, B]).unwrap() else {
            panic!("expected SBA to detach illegal aura after control change");
        };
        sba::commit(&catalog, &mut state, plan).unwrap();
        let departed = state.card(attached.id).unwrap();
        assert_eq!(departed.zone, Zone::Graveyard);
        assert!(departed.attached_to.is_none());
        assert!(departed.attachment_timestamp.is_none());
        assert!(
            !state
                .object(a_bear)
                .unwrap()
                .attachments
                .contains(&attached)
        );
        assert_eq!(
            current_characteristics(&state, &catalog, a_bear)
                .unwrap()
                .unwrap()
                .power,
            Some(2)
        );
        assert!(journal(&state).iter().any(|event| matches!(
            event.kind,
            EventKind::ZoneChanged { from: Some(object), destination: Zone::Graveyard, .. }
                if object == attached
        )));
    }

    #[test]
    fn v6_reconfigure_preserves_identity_and_counters_across_type_loss() {
        let plains = land_def(80, "Plains", "plains", ManaColor::White);
        let bear = creature_def(81, "Bear", 2, 2);
        let mut reconf = base_card(
            uuid(82),
            "Reconfigure Identity Witness",
            vec![CardType::Artifact, CardType::Creature],
        );
        reconf.subtypes = vec!["equipment".into()];
        reconf.power = Some(1);
        reconf.toughness = Some(1);
        let attach_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            },
        };
        reconf.abilities = vec![
            spell_ab(&format!("{}:spell:front", reconf.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:reconfigure-attach", reconf.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: generic_mana(1),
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
                            attachment: Some(AttachmentActivation::ReconfigureAttach),
                            ..ActivationRequirements::default()
                        },
                    },
                },
                targets: vec![attach_target],
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{}:reconfigure-unattach", reconf.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: generic_mana(1),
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
                            attachment: Some(AttachmentActivation::ReconfigureUnattach),
                            ..ActivationRequirements::default()
                        },
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::UnattachSource],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{}:counter:0", reconf.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: generic_mana(1),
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
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::AddSourceCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            attached_boost(&format!("{}:static:boost", reconf.id), 1, 1),
        ];
        let catalog = build_v6_catalog(&[plains.clone(), bear.clone(), reconf.clone()], &[]);
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fc(&reconf, A, Zone::Battlefield),
                fc(&bear, A, Zone::Battlefield),
                fc(&plains, A, Zone::Battlefield),
                fc(&plains, A, Zone::Battlefield),
                fc(&plains, A, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let src = obj(&game, &reconf, A);
        let a_bear = obj(&game, &bear, A);
        let control = game
            .snapshot()
            .state()
            .object(src)
            .unwrap()
            .control_timestamp;
        let lands: Vec<ObjectRef> = game
            .snapshot()
            .state()
            .cards()
            .filter(|c| c.definition == plains.id && c.controller == A)
            .map(|c| c.reference())
            .collect();
        let activate = |game: &Game, suffix: &str, selected: Option<ObjectRef>| {
            command(
                game,
                |a| {
                    matches!(
                        a,
                        Action::Activate { source, ability }
                            if *source == src && ability.ends_with(suffix)
                    )
                },
                selected.map_or_else(Vec::new, select_target),
            )
        };
        assert!(!current(&game).offers.iter().any(|offer| matches!(
            &offer.action,
            Action::Activate { source, ability }
                if *source == src && ability.ends_with("reconfigure-unattach")
        )));

        tap_mana(&mut game, lands[0]);
        let attach = activate(&game, "reconfigure-attach", Some(a_bear));
        game.submit(&attach).unwrap();
        resolve_top(&mut game);
        let attached_snap = game.snapshot();
        let attached_facts = current_characteristics(attached_snap.state(), &catalog, src)
            .unwrap()
            .unwrap();
        assert!(
            attached_facts.has_type(CardType::Artifact)
                && !attached_facts.has_type(CardType::Creature)
        );
        assert!(attached_facts.power.is_none());
        assert_eq!(
            current_object_attachment(attached_snap.state(), src)
                .unwrap()
                .unwrap()
                .effect,
            Some(AttachmentEffect::RemoveCreatureType)
        );
        assert_eq!(
            current_characteristics(attached_snap.state(), &catalog, a_bear)
                .unwrap()
                .unwrap()
                .power,
            Some(3)
        );
        assert!(current(&game).offers.iter().any(|offer| matches!(
            &offer.action,
            Action::Activate { source, ability }
                if *source == src && ability.ends_with("reconfigure-unattach")
        )));

        // Gain a +1/+1 counter while attached and non-creature.
        tap_mana(&mut game, lands[1]);
        let add_counter = activate(&game, ":counter:0", None);
        game.submit(&add_counter).unwrap();
        resolve_top(&mut game);
        let countered_snap = game.snapshot();
        assert_eq!(
            countered_snap.state().object(src).unwrap().counters.get("+1/+1"),
            Some(&1)
        );
        let countered_facts = current_characteristics(countered_snap.state(), &catalog, src)
            .unwrap()
            .unwrap();
        assert!(!countered_facts.has_type(CardType::Creature));
        assert!(countered_facts.power.is_none());
        assert_eq!(
            current_characteristics(countered_snap.state(), &catalog, a_bear)
                .unwrap()
                .unwrap()
                .power,
            Some(3)
        );

        // Detach via Reconfigure unattach and verify replay, identity, and counter preservation.
        tap_mana(&mut game, lands[2]);
        let unattach = activate(&game, "reconfigure-unattach", None);
        let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        restored.submit(&unattach).unwrap();
        game.submit(&unattach).unwrap();
        resolve_top(&mut restored);
        resolve_top(&mut game);
        assert_eq!(bytes(&game), bytes(&restored));
        let final_snap = game.snapshot();
        assert!(
            current_object_attachment(final_snap.state(), src)
                .unwrap()
                .is_none()
        );
        let same = final_snap.state().object(src).unwrap();
        assert_eq!(same.reference(), src);
        assert_eq!(same.control_timestamp, control);
        assert_eq!(same.counters.get("+1/+1"), Some(&1));
        assert!(journal(final_snap.state()).iter().any(|event| matches!(
            event.kind,
            EventKind::AttachmentChanged { source, target, previous: Some(prev) }
                if source == src && target == a_bear && prev == a_bear
        )));
        let restored_facts = current_characteristics(final_snap.state(), &catalog, src)
            .unwrap()
            .unwrap();
        assert!(restored_facts.has_type(CardType::Creature));
        assert_eq!(restored_facts.power, Some(2));
        assert_eq!(
            current_characteristics(final_snap.state(), &catalog, a_bear)
                .unwrap()
                .unwrap()
                .power,
            Some(2)
        );
    }

    #[test]
    fn v6_living_weapon_source_departure_still_creates_germ_cleanly() {
        let plains = land_def(90, "Plains", "plains", ManaColor::White);
        let forest = land_def(91, "Forest", "forest", ManaColor::Green);
        let mut lw = base_card(uuid(92), "Living Weapon Departure", vec![CardType::Artifact]);
        lw.subtypes = vec!["equipment".into()];
        let etb_id = format!("{}:etb:front", lw.id);
        let germ_id = format!("token:{etb_id}:0");
        lw.abilities = vec![
            spell_ab(&format!("{}:spell:front", lw.id), vec![], vec![]),
            AbilityDefinition {
                id: etb_id.clone(),
                kind: AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield,
                },
                targets: Vec::new(),
                instructions: vec![Operation::CreateTokenThenAttachSource {
                    token: germ_id.clone(),
                }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            equip_ab(&format!("{}:equip:0", lw.id), 2),
            attached_boost(&format!("{}:static:boost", lw.id), 1, 1),
        ];
        let germ = TokenDefinition {
            id: germ_id,
            parent_card: lw.id.clone(),
            parent_ability: etb_id,
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Germ Token".into(),
            card_types: vec![CardType::Artifact, CardType::Creature],
            subtypes: vec!["germ".into()],
            colors: vec![ManaColor::Black],
            power: Some(0),
            toughness: Some(0),
            keywords: Vec::new(),
            abilities: Vec::new(),
            legendary: false,
        };
        let mut destroy = base_card(uuid(93), "Shatter Witness", vec![CardType::Instant]);
        destroy.abilities.push(spell_ab(
            &format!("{}:spell:front", destroy.id),
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    controller: ControllerRelation::Any,
                    ..ObjectPredicate::default()
                },
            }],
            vec![Operation::Destroy { target: 0 }],
        ));
        let catalog = build_v6_catalog(
            &[plains.clone(), forest.clone(), lw.clone(), destroy.clone()],
            &[germ],
        );
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fc(&lw, A, Zone::Hand),
                fc(&plains, A, Zone::Battlefield),
                fc(&destroy, B, Zone::Hand),
                fc(&forest, B, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let land_a = obj(&game, &plains, A);
        let lw_hand = obj(&game, &lw, A);
        tap_mana(&mut game, land_a);
        cast(&mut game, lw_hand, None);
        resolve_top(&mut game); // Equipment enters; Living Weapon trigger goes on stack.
        let equipment = obj(&game, &lw, A);

        pass(&mut game);
        assert_eq!(game.decision_owner(), Some(B));
        let land_b = obj(&game, &forest, B);
        let shatter = obj(&game, &destroy, B);
        tap_mana(&mut game, land_b);
        cast(&mut game, shatter, Some(equipment));
        resolve_top(&mut game); // Destroy Equipment before its Living Weapon trigger resolves.
        assert_eq!(
            game.snapshot().state().card(equipment.id).unwrap().zone,
            Zone::Graveyard
        );

        let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        resolve_top(&mut game);
        resolve_top(&mut replay);
        assert_eq!(bytes(&game), bytes(&replay));
        let snap = game.snapshot();
        let state = snap.state();
        let arrivals: Vec<_> = journal(state)
            .iter()
            .filter_map(|row| match &row.kind {
                EventKind::ZoneChanged {
                    from: None,
                    origin: Zone::Outside,
                    to: Some(object),
                    destination: Zone::Battlefield,
                    entry: Some(facts),
                    details: Some(details),
                } if details.token && facts.subtypes.iter().any(|s| s == "germ") => {
                    assert_eq!((facts.power, facts.toughness), (Some(0), Some(0)));
                    Some(*object)
                }
                _ => None,
            })
            .collect();
        let [germ_ref] = *arrivals.as_slice() else {
            panic!("expected exactly one Germ token entry after source departure");
        };
        assert!(state.object(germ_ref).is_err());
        assert!(!journal(state).iter().any(|row| matches!(
            row.kind,
            EventKind::AttachmentChanged { source, .. } if source == equipment
        )));
    }

    #[test]
    fn v6_enchant_player_event_publication_and_elimination_cleanup() {
        const C: SeatId = SeatId(2);
        let plains = land_def(100, "Plains", "plains", ManaColor::White);
        let curse = aura_card(101, "Player Curse", None, Some(PlayerEnchant::Any), vec![]);
        let catalog = build_v6_catalog(&[plains.clone(), curse.clone()], &[]);
        let three_player = Fixture {
            game_id: "enchant-player-elimination".into(),
            seed: 179,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer {
                    label: "A".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "B".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "C".into(),
                    life: 40,
                },
            ],
            cards: vec![
                fc(&curse, A, Zone::Hand),
                fc(&plains, A, Zone::Battlefield),
            ],
        };
        let mut game = Game::from_checked_fixture(catalog.clone(), three_player).unwrap();
        let curse_ref = obj(&game, &curse, A);
        let plains_ref = obj(&game, &plains, A);
        tap_mana(&mut game, plains_ref);
        let legal = command(
            &game,
            |a| matches!(a, Action::Cast { source, .. } if *source == curse_ref),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        game.submit(&legal).unwrap();
        resolve_top(&mut game);
        let attached = obj(&game, &curse, A);
        let before_elim = game.snapshot();
        assert_eq!(
            before_elim.state().object(attached).unwrap().attached_to,
            Some(AttachmentTarget::Player(B))
        );
        assert!(
            before_elim
                .state()
                .player(B)
                .unwrap()
                .attachments()
                .contains(&attached)
        );
        assert!(journal(before_elim.state()).iter().any(|e| matches!(
            e.kind,
            EventKind::PlayerAttachmentChanged { source, target: B, previous: None }
                if source == attached
        )));

        pass(&mut game);
        assert_eq!(game.decision_owner(), Some(B));
        let concede = command(
            &game,
            |a| *a == Action::Concede,
            vec![ChoiceInput {
                slot: "concede".into(),
                values: vec![ChoiceValue::Option {
                    id: "confirm".into(),
                }],
            }],
        );
        game.submit(&concede).unwrap();
        let after_elim = game.snapshot();
        assert!(
            game.observe(Viewer::Seat(A))
                .unwrap()
                .player(B)
                .unwrap()
                .eliminated
        );
        assert!(journal(after_elim.state()).iter().any(|e| matches!(
            e.kind,
            EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }) if seat == B
        )));
        assert!(after_elim.state().player(B).unwrap().attachments().is_empty());
        let cleaned = after_elim.state().card(attached.id).unwrap();
        assert_eq!(cleaned.zone, Zone::Graveyard);
        assert!(cleaned.attached_to.is_none());
        assert!(cleaned.attachment_timestamp.is_none());
        assert!(matches!(game.decision_owner(), Some(seat) if seat == A || seat == C));
        restore_eq(catalog, &game);
    }

    #[test]
    fn v6_fortify_and_equip_restriction_rejection() {
        let plains = land_def(110, "Plains", "plains", ManaColor::White);
        let forest = land_def(111, "Forest", "forest", ManaColor::Green);
        let bear = creature_def(112, "Bear", 2, 2);
        let mut legend = creature_def(113, "Legend", 3, 3);
        legend.legendary = true;
        let legend_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                legendary: Some(true),
                ..equip_target_predicate()
            },
        };
        let mut legend_sword = base_card(uuid(114), "Legend Sword", vec![CardType::Artifact]);
        legend_sword.subtypes = vec!["equipment".into()];
        legend_sword.abilities = vec![
            spell_ab(&format!("{}:spell:front", legend_sword.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:equip-legendary:0", legend_sword.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: generic_mana(1),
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
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: vec![legend_req],
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        let mut fortification = base_card(uuid(115), "Fortification Witness", vec![CardType::Artifact]);
        fortification.subtypes = vec!["fortification".into()];
        fortification.abilities = vec![spell_ab(
            &format!("{}:spell:front", fortification.id),
            vec![],
            vec![],
        )];
        let mut mixed = base_card(uuid(116), "Mixed Attachment", vec![CardType::Artifact]);
        mixed.subtypes = vec!["equipment".into(), "fortification".into()];
        mixed.abilities = vec![spell_ab(&format!("{}:spell:front", mixed.id), vec![], vec![])];
        let catalog = build_v6_catalog(
            &[
                plains.clone(),
                forest.clone(),
                bear.clone(),
                legend.clone(),
                legend_sword.clone(),
                fortification.clone(),
                mixed.clone(),
            ],
            &[],
        );
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fc(&legend_sword, A, Zone::Battlefield),
                fc(&fortification, A, Zone::Battlefield),
                fc(&mixed, A, Zone::Battlefield),
                fc(&bear, A, Zone::Battlefield),
                fc(&legend, A, Zone::Battlefield),
                fc(&legend, B, Zone::Battlefield),
                fc(&plains, A, Zone::Battlefield),
                fc(&forest, A, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let sword_ref = obj(&game, &legend_sword, A);
        let fort_ref = obj(&game, &fortification, A);
        let mixed_ref = obj(&game, &mixed, A);
        let a_bear = obj(&game, &bear, A);
        let a_legend = obj(&game, &legend, A);
        let b_legend = obj(&game, &legend, B);
        let land_a = obj(&game, &plains, A);
        let forest_a = obj(&game, &forest, A);

        // Equip-restriction rejection: non-legendary and opponent legendary are rejected atomically.
        tap_mana(&mut game, land_a);
        let before = bytes(&game);
        for illegal in [a_bear, b_legend] {
            let bad = command(
                &game,
                |a| matches!(a, Action::Activate { source, .. } if *source == sword_ref),
                select_target(illegal),
            );
            assert_eq!(
                game.submit(&bad).unwrap_err().code,
                ErrorCode::InvalidSelection
            );
            assert_eq!(bytes(&game), before);
        }

        // Inadmissible equip requirement and Fortification/mixed-kind attachment rejection.
        let state = game.snapshot().restore(&catalog).unwrap();
        let foreign_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller: ControllerRelation::Any,
                ..ObjectPredicate::default()
            },
        };
        assert_eq!(
            prepare_equipment_attachment(
                &state,
                &catalog,
                sword_ref,
                a_legend,
                AttachmentPurpose::Equip {
                    activator: A,
                    requirement: &foreign_req,
                },
            )
            .unwrap_err()
            .code,
            ErrorCode::InvalidArtifact
        );
        let ordinary_req = TargetRequirement::Object {
            predicate: equip_target_predicate(),
        };
        for target in [a_bear, forest_a] {
            assert!(
                prepare_equipment_attachment(
                    &state,
                    &catalog,
                    fort_ref,
                    target,
                    AttachmentPurpose::Effect,
                )
                .unwrap()
                .is_none()
            );
            assert!(
                prepare_equipment_attachment(
                    &state,
                    &catalog,
                    fort_ref,
                    target,
                    AttachmentPurpose::Equip {
                        activator: A,
                        requirement: &ordinary_req,
                    },
                )
                .unwrap()
                .is_none()
            );
        }
        assert!(
            prepare_equipment_attachment(
                &state,
                &catalog,
                mixed_ref,
                a_bear,
                AttachmentPurpose::Effect,
            )
            .is_err()
        );

        let legal = command(
            &game,
            |a| matches!(a, Action::Activate { source, .. } if *source == sword_ref),
            select_target(a_legend),
        );
        game.submit(&legal).unwrap();
        resolve_top(&mut game);
        assert_eq!(
            game.snapshot().state().object(sword_ref).unwrap().attached_to,
            Some(AttachmentTarget::Object(a_legend))
        );
        restore_eq(catalog, &game);
    }
}
