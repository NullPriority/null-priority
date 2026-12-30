#![cfg(feature = "native-game")]

use _quorune_rules_native::game::artifacts::{Catalog, Keyword};
use _quorune_rules_native::game::attachments::{
    AuraEntry, AuraEntryFailure, AuraEntryProgress, AuraPlacement, current_object_attachment,
    prepare_aura_entry, resume_aura_entry,
};
use _quorune_rules_native::game::events::{EventKind, ZoneProposal, move_zone_attached};
use _quorune_rules_native::game::layers::current_characteristics;
use _quorune_rules_native::game::scheduler::{self, SchedulerEvent};
use _quorune_rules_native::game::state::{
    AttachmentTarget, Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectKind, ObjectRef,
    SeatId, Snapshot, State, Zone,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Decision, Selection, Target,
};
use _quorune_rules_native::game::{ErrorCode, Game, Transition, Viewer};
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
    let packet = _quorune_rules_native::game::view::browser::capture(&visible).unwrap();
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

            use _quorune_rules_native::game::combat::{CombatEvent, declaration_slot_id};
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
            let received: Vec<_> = _quorune_rules_native::game::events::journal(state)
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
                    _quorune_rules_native::game::events::event_at(state, *hit).map(|event| &event.kind),
                    Some(EventKind::Damage {
                        source: origin,
                        target: _quorune_rules_native::game::events::DamageTarget::Player(B),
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
    use _quorune_rules_native::game::events::journal;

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
    use _quorune_rules_native::game::artifacts::CardType;
    use _quorune_rules_native::game::state::AttachmentEffect;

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
