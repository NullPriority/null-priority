//! Exercise each real card in the reviewed four-deck pod through the Rust
//! session. Expectations come from pinned printed data, independently of
//! the pack. This is a wiring witness, not every interaction of a card.
use _np_rules_native::game::{
    Catalog, Command, Game, Viewer,
    artifacts::CapabilityProfile,
    state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone},
    wire::{Action, ChoiceInput, ChoiceValue, Selection, Target},
};
use serde_json::Value;
use std::{
    collections::{BTreeMap, BTreeSet},
    sync::Arc,
};

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn issued_command(game: &Game, pick: impl Fn(&Action) -> bool, target: Option<Target>) -> Command {
    let pilot = game.decision_owner().unwrap();
    let d = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
    let offer = d
        .offers
        .iter()
        .find(|o| pick(&o.action))
        .unwrap_or_else(|| {
            panic!(
                "expected action among {:?}",
                d.offers.iter().map(|o| &o.action).collect::<Vec<_>>()
            )
        });
    let mut selection = Selection::default();
    if let Some(target) = target {
        let value = ChoiceValue::Target { target };
        let slot = offer
            .choices
            .iter()
            .find(|s| s.options.contains(&value))
            .expect("specific legal target");
        selection.choices.push(ChoiceInput {
            slot: slot.id.clone(),
            values: vec![value],
        });
    }
    Command {
        pilot,
        expected_revision: d.revision,
        decision_id: d.id,
        offer_id: offer.id,
        selection,
    }
}

fn act(game: &mut Game, pick: impl Fn(&Action) -> bool, target: Option<Target>) {
    let command = issued_command(game, pick, target);
    game.submit(&command)
        .unwrap_or_else(|e| panic!("{command:?}: {e}"));
}

fn settle(game: &mut Game, target: Target) {
    for _ in 0..32 {
        let view = game
            .observe(Viewer::Seat(game.decision_owner().unwrap()))
            .unwrap();
        let d = view.decision.unwrap();
        if d.offers
            .iter()
            .any(|o| matches!(o.action, Action::ChooseTriggerTargets { .. }))
        {
            act(
                game,
                |a| matches!(a, Action::ChooseTriggerTargets { .. }),
                Some(target),
            );
        } else if !view.stack.is_empty() {
            act(game, |a| *a == Action::Pass, None);
        } else {
            return;
        }
    }
    panic!("resolution exceeded bounded priority window");
}

fn check_stats(card: &_np_rules_native::game::view::CardView, row: &Value) {
    if let Some(power) = row["power"].as_i64() {
        assert_eq!(card.power, Some(power as i32), "power");
        assert_eq!(
            card.toughness,
            Some(row["toughness"].as_i64().unwrap() as i32),
            "toughness"
        );
    }
    let actual = serde_json::to_value(&card.keywords).unwrap();
    if let Some(keys) = row["keywords"].as_array() {
        for k in keys {
            assert!(
                actual.as_array().unwrap().contains(k),
                "missing {k} in {actual}"
            );
        }
    }
}

fn exercise(catalog: Arc<Catalog>, id: &str, row: &Value) {
    let name = row["name"].as_str().unwrap();
    let kind = row["type"].as_str().unwrap();
    let def = catalog.cards().find(|c| c.id.as_str() == id).unwrap();
    assert_eq!(def.name, name);
    let mut cards = Vec::new();
    let mut add = |name: &str, owner, zone| {
        let definition = catalog.cards().find(|c| c.name == name).unwrap().id.clone();
        cards.push(FixtureCard {
            definition,
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        });
    };
    add(name, A, Zone::Hand);
    add("Ancient Crab", A, Zone::Battlefield);
    add("Ornithopter", B, Zone::Battlefield);
    let follow_up = match name {
        "Sram, Senior Edificer" => Some(("Bone Saw", None)),
        _ if row["landfall_draw_and_life"] == true => Some(("Forest", None)),
        "Talrand, Sky Summoner" | "Torbran, Thane of Red Fell" => {
            Some(("Shock", Some(Target::Player { seat: B })))
        }
        _ => None,
    };
    if let Some((spell, _)) = follow_up {
        add(spell, A, Zone::Hand);
    }
    for _ in 0..6 {
        add("Plains", A, Zone::Library);
    }
    use _np_rules_native::game::artifacts::ManaColor;
    for (land, sources) in [
        ("Island", 4),
        ("Mountain", 4),
        ("Plains", 4),
        (
            "Forest",
            if def.colors.contains(&ManaColor::Green) {
                5
            } else {
                0
            },
        ),
        (
            "Swamp",
            if def.colors.contains(&ManaColor::Black) {
                3
            } else {
                0
            },
        ),
    ] {
        for _ in 0..sources {
            add(land, A, Zone::Battlefield);
        }
    }
    if kind == "counter" {
        add("Shock", B, Zone::Hand);
        add("Mountain", B, Zone::Battlefield);
    }
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: format!("roster-{id}"),
            seed: 111,
            first_player: A,
            config: GameConfig::default(),
            players: (0..4)
                .map(|i| FixturePlayer {
                    label: format!("S{i}"),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap();
    let start = game.observe(Viewer::Seat(A)).unwrap();
    let actor = start.player(A).unwrap();
    let source = actor
        .hand
        .iter()
        .find(|card| card.definition.as_deref() == Some(id))
        .unwrap()
        .reference;
    let crab = actor
        .battlefield
        .iter()
        .find(|c| c.name.as_deref() == Some("Ancient Crab"))
        .unwrap()
        .reference;
    let victim = start
        .player(B)
        .unwrap()
        .battlefield
        .iter()
        .find(|c| c.name.as_deref() == Some("Ornithopter"))
        .unwrap()
        .reference;
    let enemy = Target::Object { object: victim };
    let friendly = Target::Object { object: crab };
    let target = match kind {
        "counter" => {
            act(&mut game, |a| *a == Action::Pass, None);
            act(
                &mut game,
                |a| matches!(a, Action::Cast { .. }),
                Some(Target::Player { seat: A }),
            );
            let lower = game.observe(Viewer::Spectator).unwrap().stack[0].id;
            for _ in 0..4 {
                if game.decision_owner() == Some(A) {
                    break;
                }
                act(&mut game, |a| *a == Action::Pass, None);
            }
            Some(Target::Stack { stack: lower })
        }
        "burn" => Some(Target::Player { seat: B }),
        "trick" => Some(friendly),
        "bounce" | "destroy" | "shrink" => Some(enemy),
        _ => None,
    };
    act(
        &mut game,
        |action| match action {
            Action::PlayLand { source: s } => kind == "land" && *s == source,
            Action::Cast { source: s, .. } => kind != "land" && *s == source,
            _ => false,
        },
        target,
    );
    let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
    for path in [&mut game, &mut restored] {
        settle(path, enemy);
        if let Some((spell, aim)) = follow_up {
            let view = path.observe(Viewer::Seat(A)).unwrap();
            let card = view
                .player(A)
                .unwrap()
                .hand
                .iter()
                .find(|c| c.name.as_deref() == Some(spell))
                .unwrap()
                .reference;
            act(
                path,
                |a| match a {
                    Action::PlayLand { source } => spell == "Forest" && *source == card,
                    Action::Cast { source, .. } => spell != "Forest" && *source == card,
                    _ => false,
                },
                aim,
            );
            settle(path, enemy);
        }
        if kind == "equip" {
            let view = path.observe(Viewer::Seat(A)).unwrap();
            let equipment = view
                .player(A)
                .unwrap()
                .battlefield
                .iter()
                .find(|c| c.definition.as_deref() == Some(id))
                .unwrap()
                .reference;
            act(
                path,
                |a| matches!(a,Action::Activate{source,..}if *source==equipment),
                Some(friendly),
            );
            settle(path, enemy);
        }
    }
    assert_eq!(game.snapshot(), restored.snapshot());
    let view = game.observe(Viewer::Seat(A)).unwrap();
    let me = view.player(A).unwrap();
    let other = view.player(B).unwrap();
    let drawn = match name {
        "Cloudkin Seer"
        | "Spirited Companion"
        | "Sram, Senior Edificer"
        | "Elvish Visionary"
        | "Llanowar Visionary"
        | "Wall of Blossoms" => 1,
        _ if row["landfall_draw_and_life"] == true => 1,
        _ if matches!(kind, "draw" | "trick") => row["count"].as_u64().unwrap() as usize,
        _ => 0,
    };
    assert_eq!(me.hand_count, drawn, "hand");
    assert_eq!(me.library_count, 6 - drawn, "library");
    assert_eq!(
        me.life,
        if row["landfall_draw_and_life"] == true {
            41
        } else {
            40
        }
    );
    if name == "Skeleton Archer" {
        let target = other
            .battlefield
            .iter()
            .find(|c| c.reference == victim)
            .unwrap();
        assert_eq!(target.marked_damage, 1);
    }
    if matches!(kind, "destroy" | "shrink") {
        assert!(other.battlefield.iter().all(|c| c.reference != victim));
        assert_eq!(other.graveyard.len(), 1);
        assert_eq!(other.graveyard[0].name.as_deref(), Some("Ornithopter"));
        assert!(other.hand.is_empty());
        assert_eq!(other.hand_count, 0);
    }
    if name == "Flametongue Kavu" {
        assert_eq!(other.graveyard[0].name.as_deref(), Some("Ornithopter"));
    }
    if name == "Talrand, Sky Summoner" {
        let drakes = me
            .battlefield
            .iter()
            .filter(|c| {
                c.power == Some(2)
                    && c.toughness == Some(2)
                    && c.keywords
                        .contains(&_np_rules_native::game::artifacts::Keyword::Flying)
            })
            .count();
        assert_eq!(drakes, 1);
    }
    assert_eq!(
        other.life,
        if name == "Talrand, Sky Summoner" {
            38
        } else if name == "Torbran, Thane of Red Fell" {
            36
        } else if kind == "burn" {
            40 - row["count"].as_i64().unwrap() as i32
        } else {
            40
        }
    );
    if kind == "bounce" || matches!(name, "Aether Adept" | "Man-o'-War") {
        assert!(!other.battlefield.iter().any(|c| c.reference == victim));
        assert_eq!(other.hand_count, 1);
    }
    if kind == "counter" {
        assert_eq!(other.graveyard[0].name.as_deref(), Some("Shock"));
    }
    if matches!(kind, "permanent" | "land" | "equip") {
        let entrant = me
            .battlefield
            .iter()
            .find(|c| {
                c.definition.as_deref() == Some(id)
                    && !actor
                        .battlefield
                        .iter()
                        .any(|old| old.reference == c.reference)
            })
            .expect("actual source entered");
        if kind == "permanent" {
            check_stats(entrant, row);
        }
    } else {
        assert!(
            me.graveyard
                .iter()
                .any(|c| c.definition.as_deref() == Some(id))
        );
    }
    if kind == "tokens" {
        let new: Vec<_> = me
            .battlefield
            .iter()
            .filter(|c| {
                !actor
                    .battlefield
                    .iter()
                    .any(|old| old.reference == c.reference)
            })
            .collect();
        assert_eq!(new.len(), row["count"].as_u64().unwrap() as usize);
        for token in new {
            check_stats(token, row);
        }
    }
    let carrier = me.battlefield.iter().find(|c| c.reference == crab).unwrap();
    if kind == "trick" || kind == "equip" {
        check_stats(carrier, row);
    }
    if name == "Glorious Anthem" {
        assert_eq!((carrier.power, carrier.toughness), (Some(2), Some(6)));
    }
}

#[test]
#[ignore = "requires reviewed development V2 pack and independent printed cases"]
fn play_every_benchmark_card_and_restore_at_resolution() {
    exercise_pod(false, false);
}

#[test]
#[ignore = "requires all printed V2 fixture cases, including quarantined decks"]
fn probe_all_registered_cards_without_qualifying_a_deck() {
    exercise_pod(true, false);
}

#[test]
#[ignore = "requires a newly emitted V6 fixture and the original V2 deck registrations"]
fn probe_all_registered_cards_on_v6_with_identical_decks() {
    exercise_pod(true, true);
}

fn exercise_pod(all: bool, v6: bool) {
    let read = |key| std::fs::read(std::env::var_os(key).unwrap()).unwrap();
    let pack = read("NP_SIM_ROSTER_PACK");
    let catalog =
        Arc::new(Catalog::from_json_for(&pack, CapabilityProfile::CommanderReview).unwrap());
    assert_eq!(
        catalog.fingerprint(),
        "0e18ce66335c78321b86551c3a399d717a4b87f3440d2fca5eba3a41fb824d80"
    );
    let catalog = if v6 {
        let bytes = read("NP_SIM_ROSTER_V6");
        let candidate = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        assert_eq!(candidate.schema_version(), 6);
        assert_eq!(
            serde_json::to_value(candidate.decks()).unwrap(),
            serde_json::to_value(catalog.decks()).unwrap()
        );
        Arc::new(candidate)
    } else {
        catalog
    };
    let rows: BTreeMap<String, Value> = serde_json::from_slice(&read(if all {
        "NP_SIM_ALL_FIXTURE_CASES"
    } else {
        "NP_SIM_ROSTER_CASES"
    }))
    .unwrap();
    let mut ids = BTreeSet::new();
    let certified = ["Armory", "Sky patrol", "Cinder line", "Wing guard"];
    for d in catalog
        .decks()
        .iter()
        .filter(|d| all || certified.contains(&d.name.as_str()))
    {
        ids.insert(d.commander.as_str().to_owned());
        ids.extend(d.main.iter().map(|m| m.card.as_str().to_owned()));
    }
    assert_eq!(ids.len(), if all { 259 } else { 181 });
    assert_eq!(ids, rows.keys().cloned().collect());
    let mut failed = Vec::new();
    for (id, row) in &rows {
        if std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            exercise(catalog.clone(), id, row)
        }))
        .is_err()
        {
            failed.push(row["name"].as_str().unwrap());
        }
    }
    assert!(failed.is_empty(), "failed real-card probes {failed:?}");
}

#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn elvish_visionary_draws_only_for_its_controller_after_the_trigger_resolves() {
    const ID: &str = "c6a3a882-a127-4590-93d7-679ef4313efe";
    let raw = std::fs::read(std::env::var_os("NP_SIM_ROSTER_PACK").unwrap()).unwrap();
    let catalog =
        Arc::new(Catalog::from_json_for(&raw, CapabilityProfile::CommanderReview).unwrap());
    let seats = [A, B, SeatId(2), SeatId(3)];
    for (i, &caster) in seats.iter().enumerate() {
        let rival = seats[(i + 1) % 4];
        for counter in [false, true] {
            let mut cards = Vec::new();
            let mut add = |name: &str, owner, zone| {
                let definition = catalog.cards().find(|c| c.name == name).unwrap().id.clone();
                cards.push(FixtureCard {
                    definition,
                    owner,
                    controller: owner,
                    zone,
                    tapped: false,
                    commander: false,
                });
            };
            for &s in &seats {
                add("Plains", s, Zone::Library);
            }
            add("Elvish Visionary", caster, Zone::Hand);
            for _ in 0..2 {
                add("Forest", caster, Zone::Battlefield);
                add("Island", rival, Zone::Battlefield);
            }
            add("Counterspell", rival, Zone::Hand);
            let mut game = Game::from_checked_fixture(
                catalog.clone(),
                Fixture {
                    game_id: "entry-draw".into(),
                    seed: 513,
                    first_player: caster,
                    config: GameConfig::default(),
                    players: (0..4)
                        .map(|j| FixturePlayer {
                            label: format!("S{j}"),
                            life: 40,
                        })
                        .collect(),
                    cards,
                },
            )
            .unwrap();
            let before = game.observe(Viewer::Seat(caster)).unwrap();
            let original = before.player(caster).unwrap();
            assert_eq!(original.hand[0].definition.as_deref(), Some(ID));
            let source = original.hand[0].reference;
            act(
                &mut game,
                |a| matches!(a,Action::Cast{source:s,..} if *s==source),
                None,
            );
            let cast = game.observe(Viewer::Spectator).unwrap();
            assert_eq!(
                cast.player(caster)
                    .unwrap()
                    .battlefield
                    .iter()
                    .filter(|c| c.tapped)
                    .count(),
                2
            );
            assert_eq!(cast.stack.len(), 1);
            let spell = cast.stack[0].id;
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let mut responded = false;
            let mut trigger = false;
            for _ in 0..24 {
                let public = game.observe(Viewer::Spectator).unwrap();
                if public.stack.is_empty() {
                    break;
                }
                let me = public.player(caster).unwrap();
                if me
                    .battlefield
                    .iter()
                    .any(|c| c.definition.as_deref() == Some(ID))
                {
                    trigger = true;
                    assert_eq!(public.stack.len(), 1);
                    assert_eq!(public.stack[0].controller, caster);
                    assert_eq!(me.hand_count, 0);
                    assert_eq!(me.library_count, 1);
                }
                let cmd = if counter && !responded && game.decision_owner() == Some(rival) {
                    responded = true;
                    issued_command(
                        &game,
                        |a| matches!(a, Action::Cast { .. }),
                        Some(Target::Stack { stack: spell }),
                    )
                } else {
                    issued_command(&game, |a| *a == Action::Pass, None)
                };
                let a = game.submit(&cmd).unwrap();
                let b = restored.submit(&cmd).unwrap();
                assert_eq!(
                    serde_json::to_value(a).unwrap(),
                    serde_json::to_value(b).unwrap()
                );
                assert_eq!(game.snapshot(), restored.snapshot());
            }
            assert_eq!(responded, counter);
            assert_eq!(trigger, !counter);
            for &observer in &seats {
                let seen = game.observe(Viewer::Seat(observer)).unwrap();
                assert!(seen.stack.is_empty());
                for p in &seen.players {
                    let draws = usize::from(!counter && p.seat == caster);
                    let card_kept = usize::from(!counter && p.seat == rival);
                    assert_eq!(p.library_count, 1 - draws);
                    assert_eq!(p.hand_count, draws + card_kept);
                    if p.seat != observer {
                        assert!(p.hand.is_empty());
                    } else if draws == 1 {
                        assert_eq!(p.hand[0].name.as_deref(), Some("Plains"));
                    }
                }
                let me = seen.player(caster).unwrap();
                assert_eq!(
                    me.graveyard
                        .iter()
                        .any(|c| c.definition.as_deref() == Some(ID)),
                    counter
                );
            }
        }
    }
}

// Pre-combat opportunities identified in the original paired schedule.
// Keep the two policies on the same state to separate targeting from variance.
#[test]
#[ignore = "requires reviewed development V2 pack"]
fn strategy_uses_visible_keyword_opportunities_and_holds_irrelevant_tricks() {
    use _np_rules_native::game::{
        artifacts::Keyword,
        policy::{Policy, PolicyVersion},
    };
    let pack = std::fs::read(std::env::var_os("NP_SIM_ROSTER_PACK").unwrap()).unwrap();
    let catalog =
        Arc::new(Catalog::from_json_for(&pack, CapabilityProfile::CommanderReview).unwrap());
    for (name, zone, reason, keyword) in [
        (
            "Fireshrieker",
            Zone::Battlefield,
            "equip_carrier",
            Some(Keyword::DoubleStrike),
        ),
        (
            "Swiftfoot Boots",
            Zone::Battlefield,
            "equip_carrier",
            Some(Keyword::Haste),
        ),
        (
            "Assault Strobe",
            Zone::Hand,
            "precombat_pressure",
            Some(Keyword::DoubleStrike),
        ),
        (
            "Expedite",
            Zone::Hand,
            "enable_attack",
            Some(Keyword::Haste),
        ),
        ("Jump", Zone::Hand, "pass", None),
        ("Brute Force", Zone::Hand, "pass", None),
    ] {
        let mut cards = Vec::new();
        let mut add = |n: &str, zone| {
            cards.push(FixtureCard {
                definition: catalog.cards().find(|c| c.name == n).unwrap().id.clone(),
                owner: A,
                controller: A,
                zone,
                tapped: false,
                commander: false,
            });
        };
        add(name, zone);
        let fresh = matches!(keyword, Some(Keyword::Haste));
        add(
            "Goblin Roughrider",
            if fresh { Zone::Hand } else { Zone::Battlefield },
        );
        for _ in 0..6 {
            add("Mountain", Zone::Battlefield);
        }
        add("Island", Zone::Battlefield);
        add("Plains", Zone::Library);
        add("Mountain", Zone::Library);
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: format!("keyword-{name}"),
                seed: 55,
                first_player: A,
                config: GameConfig::default(),
                players: (0..4)
                    .map(|i| FixturePlayer {
                        label: format!("P{i}"),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        if fresh {
            let source = game
                .observe(Viewer::Seat(A))
                .unwrap()
                .player(A)
                .unwrap()
                .hand
                .iter()
                .find(|c| c.name.as_deref() == Some("Goblin Roughrider"))
                .unwrap()
                .reference;
            act(
                &mut game,
                |a| matches!(a,Action::Cast{source:s,..}if *s==source),
                None,
            );
            settle(&mut game, Target::Player { seat: B });
        }
        let before = game.snapshot();
        let mut old = Game::restore(catalog.clone(), before.clone()).unwrap();
        let mut control = Policy::with_version(A, 55, PolicyVersion::V7);
        let (cmd, _, issued) = old.submit_pilot_recorded(A, &mut control).unwrap().unwrap();
        assert_eq!(
            issued
                .offers
                .iter()
                .find(|o| o.id == cmd.offer_id)
                .unwrap()
                .action,
            Action::Pass,
            "V7 control {name}"
        );
        let mut pilot = Policy::with_version(A, 55, PolicyVersion::V8);
        pilot.enable_decision_trace();
        let (cmd, step, _) = game.submit_pilot_recorded(A, &mut pilot).unwrap().unwrap();
        let trace = pilot.take_decision_trace().unwrap();
        assert_eq!(
            trace.offers[trace.chosen_index].reason, reason,
            "{name}: {trace:?}"
        );
        let mut replay = Game::restore(catalog.clone(), before).unwrap();
        assert_eq!(
            serde_json::to_value(replay.submit(&cmd).unwrap()).unwrap(),
            serde_json::to_value(step).unwrap()
        );
        if let Some(k) = keyword {
            assert!(
                trace
                    .details
                    .iter()
                    .any(|d| d.selected && d.reason == reason)
            );
            for path in [&mut game, &mut replay] {
                settle(path, Target::Player { seat: B });
            }
            let view = game.observe(Viewer::Seat(A)).unwrap();
            let actor = view.player(A).unwrap();
            let holder = actor
                .battlefield
                .iter()
                .find(|c| c.name.as_deref() == Some("Goblin Roughrider"))
                .unwrap();
            assert!(holder.keywords.contains(&k), "{name}");
            if name == "Expedite" {
                assert_eq!(actor.hand_count, 1);
            }
        }
        assert_eq!(game.snapshot(), replay.snapshot());
    }
}

// Feature tests exercise the pilot against real, printed spells without
// hard-coding card identities in the decision rules.
#[test]
#[ignore = "requires a reviewed pack with the green fixture cards"]
fn goreclaw_reduces_only_generic_mana_and_never_loses_a_green_pip() {
    for (spell, payable) in [
        ("Gigantosaurus", 5),
        ("Rumbling Baloth", 2),
        ("Hollowhenge Beast", 3),
        ("War Mammoth", 4),
    ] {
        for sources in [payable - 1, payable, payable + 1] {
            let mut cards = vec![
                ("Goreclaw, Terror of Qal Sisma", A, Zone::Battlefield, false),
                (spell, A, Zone::Hand, false),
            ];
            cards.extend(std::iter::repeat_n(
                ("Forest", A, Zone::Battlefield, false),
                sources,
            ));
            let mut game = pressure_fixture([40; 4], &cards);
            let before = game.observe(Viewer::Seat(A)).unwrap();
            let source = before.player(A).unwrap().hand[0].reference;
            let relevant = |a: &Action| matches!(a,Action::Cast{source:s,..} if *s==source);
            let offered = before
                .decision
                .as_ref()
                .unwrap()
                .offers
                .iter()
                .any(|o| relevant(&o.action));
            assert_eq!(
                offered,
                sources >= payable,
                "{spell} with {sources} forests"
            );
            if !offered {
                continue;
            }
            let cmd = issued_command(&game, relevant, None);
            game.submit(&cmd)
                .unwrap_or_else(|err| panic!("{spell} with {sources}: {err}"));
            let cast = game.observe(Viewer::Seat(A)).unwrap();
            assert_eq!(cast.stack.len(), 1);
            assert_eq!(
                cast.player(A)
                    .unwrap()
                    .battlefield
                    .iter()
                    .filter(|c| c.tapped)
                    .count(),
                payable,
                "{spell}"
            );
            settle(&mut game, Target::Player { seat: B });
            let resolved = game.observe(Viewer::Seat(A)).unwrap();
            assert!(
                resolved
                    .player(A)
                    .unwrap()
                    .battlefield
                    .iter()
                    .any(|c| c.name.as_deref() == Some(spell))
            );
        }
    }
}

fn pressure_fixture(life: [i32; 4], selected: &[(&str, SeatId, Zone, bool)]) -> Game {
    let raw = std::fs::read(std::env::var_os("NP_SIM_ROSTER_PACK").unwrap()).unwrap();
    let catalog =
        Arc::new(Catalog::from_json_for(&raw, CapabilityProfile::CommanderReview).unwrap());
    let cards = selected
        .iter()
        .map(|&(name, owner, zone, tapped)| FixtureCard {
            definition: catalog.cards().find(|c| c.name == name).unwrap().id.clone(),
            owner,
            controller: owner,
            zone,
            tapped,
            commander: false,
        })
        .collect();
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: "public-pressure".to_owned(),
            seed: 17,
            first_player: A,
            config: GameConfig::default(),
            players: life
                .into_iter()
                .enumerate()
                .map(|(i, life)| FixturePlayer {
                    label: format!("P{i}"),
                    life,
                })
                .collect(),
            cards,
        },
    )
    .unwrap()
}

#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn pressure_recognizes_only_the_controllers_visible_addition() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for (controller, preset) in [
        (A, PolicyVersion::V9),
        (B, PolicyVersion::V9),
        (A, PolicyVersion::V13),
        (B, PolicyVersion::V13),
    ] {
        let mut game = pressure_fixture(
            [40, 5, 40, 40],
            &[
                ("Mountain", A, Zone::Battlefield, false),
                ("Lightning Bolt", A, Zone::Hand, false),
                (
                    "Torbran, Thane of Red Fell",
                    controller,
                    Zone::Battlefield,
                    false,
                ),
                ("Phantom Monster", B, Zone::Battlefield, false),
            ],
        );
        let mut pilot = Policy::with_version(A, 17, preset);
        pilot.enable_decision_trace();
        let (cmd, _) = game
            .submit_pilot_with_command(A, &mut pilot)
            .unwrap()
            .unwrap();
        let trace = pilot.take_decision_trace().unwrap();
        let chosen = &trace.offers[trace.chosen_index];
        let target = cmd
            .selection
            .choices
            .iter()
            .find(|s| s.slot == "target_0")
            .unwrap()
            .values[0]
            .clone();
        if controller == A {
            assert_eq!(chosen.reason, "amplified_finish");
            assert_eq!(
                target,
                ChoiceValue::Target {
                    target: Target::Player { seat: B }
                }
            );
            settle(&mut game, Target::Player { seat: B });
            assert!(
                game.observe(Viewer::Seat(A))
                    .unwrap()
                    .player(B)
                    .unwrap()
                    .eliminated
            );
        } else {
            assert_ne!(chosen.reason, "amplified_finish");
            assert!(matches!(
                target,
                ChoiceValue::Target {
                    target: Target::Object { .. }
                }
            ));
        }
    }
}

#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn pressure_removes_uncovered_flying_damage_before_a_larger_ground_body() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    let mut game = pressure_fixture(
        [3, 25, 40, 40],
        &[
            ("Torbran, Thane of Red Fell", A, Zone::Battlefield, false),
            ("Mountain", A, Zone::Battlefield, false),
            ("Mountain", A, Zone::Battlefield, false),
            ("Mountain", A, Zone::Battlefield, false),
            ("Mountain", A, Zone::Battlefield, false),
            ("Flame Lash", A, Zone::Hand, false),
            ("Water Elemental", B, Zone::Battlefield, true),
            ("Phantom Monster", B, Zone::Battlefield, false),
        ],
    );
    let mut pilot = Policy::with_version(A, 17, PolicyVersion::V9);
    pilot.enable_decision_trace();
    game.submit_pilot(A, &mut pilot).unwrap().unwrap();
    let trace = pilot.take_decision_trace().unwrap();
    assert_eq!(
        trace.offers[trace.chosen_index].reason,
        "cover_lethal_flyer"
    );
    settle(&mut game, Target::Player { seat: B });
    let v = game.observe(Viewer::Seat(A)).unwrap();
    let opponent = v.player(B).unwrap();
    assert_eq!(
        opponent.graveyard[0].name.as_deref(),
        Some("Phantom Monster")
    );
    assert_eq!(opponent.life, 25);
}

#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn pressure_saves_a_relevant_flying_guard_without_forfeiting_lethal() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for (life, enemy, hold) in [(8, 40, true), (40, 40, false), (8, 4, false)] {
        let mut game = pressure_fixture(
            [life, enemy, 40, 40],
            &[
                ("Air Elemental", A, Zone::Battlefield, false),
                ("Phantom Monster", B, Zone::Battlefield, true),
            ],
        );
        for _ in 0..32 {
            let actor = game.decision_owner().unwrap();
            if game
                .observe(Viewer::Seat(actor))
                .unwrap()
                .decision
                .unwrap()
                .offers
                .iter()
                .any(|o| o.action == Action::DeclareAttackers)
            {
                break;
            }
            act(&mut game, |a| *a == Action::Pass, None);
        }
        let mut pilot = Policy::with_version(A, 17, PolicyVersion::V9);
        pilot.enable_decision_trace();
        let (cmd, _, issued) = game.submit_pilot_recorded(A, &mut pilot).unwrap().unwrap();
        assert!(
            issued
                .offers
                .iter()
                .any(|o| o.action == Action::DeclareAttackers)
        );
        assert_eq!(cmd.selection.choices.is_empty(), hold);
        let trace = pilot.take_decision_trace().unwrap();
        assert_eq!(
            trace
                .details
                .iter()
                .any(|d| d.reason == "reserve_air_defense"),
            hold
        );
    }
}

// The benchmark decks contain visible payoffs that are cheap to establish
// and matter before the next cast or attack.
#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn initiative_accelerates_and_sequences_a_cast_trigger() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for (payoff, reason) in [
        ("Sol Ring", "early_acceleration"),
        ("Sram, Senior Edificer", "establish_cast_or_attack_payoff"),
    ] {
        let mut game = pressure_fixture(
            [40; 4],
            &[
                (payoff, A, Zone::Hand, false),
                ("Bonesplitter", A, Zone::Hand, false),
                ("Goblin Roughrider", A, Zone::Hand, false),
                ("Mountain", A, Zone::Battlefield, false),
                ("Plains", A, Zone::Battlefield, false),
                ("Plains", A, Zone::Battlefield, false),
                ("Plains", A, Zone::Library, false),
                ("Plains", A, Zone::Library, false),
                ("Plains", A, Zone::Library, false),
                ("Plains", A, Zone::Library, false),
                ("Plains", A, Zone::Library, false),
            ],
        );
        let mut pilot = Policy::with_version(A, 17, PolicyVersion::V10);
        pilot.enable_decision_trace();
        let (cmd, _, issued) = game.submit_pilot_recorded(A, &mut pilot).unwrap().unwrap();
        let trace = pilot.take_decision_trace().unwrap();
        assert_eq!(trace.offers[trace.chosen_index].reason, reason, "{trace:?}");
        assert_eq!(issued.offers[trace.chosen_index].id, cmd.offer_id);
        settle(&mut game, Target::Player { seat: B });
        let v = game.observe(Viewer::Seat(A)).unwrap();
        assert!(
            v.player(A)
                .unwrap()
                .battlefield
                .iter()
                .any(|c| c.name.as_deref() == Some(payoff))
        );
        if payoff == "Sram, Senior Edificer" {
            game.submit_pilot(A, &mut pilot).unwrap().unwrap();
            settle(&mut game, Target::Player { seat: B });
            assert_eq!(
                game.observe(Viewer::Seat(A))
                    .unwrap()
                    .player(A)
                    .unwrap()
                    .library_count,
                4
            );
        }
    }
}

#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn tempo_uses_immediate_payoffs_and_does_not_overvalue_delayed_mana() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for (name, context, reason) in [
        ("Sol Ring", "Plains", "early_acceleration"),
        ("Hedron Archive", "Plains", "cast_card_value"),
        (
            "Sram, Senior Edificer",
            "Bonesplitter",
            "establish_cast_or_attack_payoff",
        ),
        ("Sram, Senior Edificer", "Ancient Crab", "cast_card_value"),
    ] {
        let mut game = pressure_fixture(
            [40; 4],
            &[
                (name, A, Zone::Hand, false),
                (context, A, Zone::Hand, false),
                ("Goblin Roughrider", A, Zone::Hand, false),
                ("Mountain", A, Zone::Battlefield, false),
                ("Plains", A, Zone::Battlefield, false),
                ("Plains", A, Zone::Battlefield, false),
                ("Island", A, Zone::Battlefield, false),
                ("Plains", A, Zone::Library, false),
                ("Plains", A, Zone::Library, false),
                ("Plains", A, Zone::Library, false),
                ("Plains", A, Zone::Library, false),
                ("Plains", A, Zone::Library, false),
            ],
        );
        let first = game.observe(Viewer::Seat(A)).unwrap();
        let mut pilot = Policy::with_version(A, 17, PolicyVersion::V11);
        pilot.enable_decision_trace();
        let (_, _, d) = game.submit_pilot_recorded(A, &mut pilot).unwrap().unwrap();
        let trace = pilot.take_decision_trace().unwrap();
        let i = d
            .offers
            .iter()
            .position(|o| match o.action {
                Action::Cast { source, .. } => {
                    first.visible_card(source).unwrap().name.as_deref() == Some(name)
                }
                _ => false,
            })
            .unwrap();
        assert_eq!(
            trace.offers[i].reason, reason,
            "{name} with {context}: {trace:?}"
        );
        if name == "Hedron Archive" {
            assert!(
                trace.offers[i].rank.unwrap()
                    > trace
                        .offers
                        .iter()
                        .find(|o| o.reason == "cast_card_value" && o.score.unwrap() > 60)
                        .unwrap()
                        .rank
                        .unwrap()
            );
        }
    }
}

#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn color_pilot_preserves_a_shared_cast_while_opening_double_black() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    let mut game = pressure_fixture(
        [40; 4],
        &[
            ("Forest", A, Zone::Battlefield, false),
            ("Forest", A, Zone::Battlefield, false),
            ("Ornithopter of Paradise", A, Zone::Battlefield, false),
            ("Forest", A, Zone::Hand, false),
            ("Swamp", A, Zone::Hand, false),
            ("Gifted Aetherborn", A, Zone::Hand, false),
            ("Jagwasp Swarm", A, Zone::Hand, false),
            ("Island", A, Zone::Library, false),
        ],
    );
    let mut pilot = Policy::with_version(A, 17, PolicyVersion::V21);
    let before = game.observe(Viewer::Seat(A)).unwrap();
    let (cmd, _, decision) = game.submit_pilot_recorded(A, &mut pilot).unwrap().unwrap();
    let chosen = decision
        .offers
        .iter()
        .find(|o| o.id == cmd.offer_id)
        .unwrap();
    let Action::PlayLand { source } = chosen.action else {
        panic!("expected land")
    };
    assert_eq!(
        before.visible_card(source).unwrap().name.as_deref(),
        Some("Swamp")
    );
    let after = game.observe(Viewer::Seat(A)).unwrap();
    for name in ["Gifted Aetherborn", "Jagwasp Swarm"] {
        assert!(after.decision.as_ref().unwrap().offers.iter().any(|o|
            matches!(o.action, Action::Cast{source,..} if after.visible_card(source).unwrap().name.as_deref()==Some(name))));
    }
}

#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn color_pilot_counts_only_currently_available_mana_creatures() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for tapped in [true, false] {
        let mut game = pressure_fixture(
            [40; 4],
            &[
                ("Forest", A, Zone::Battlefield, false),
                ("Llanowar Elves", A, Zone::Battlefield, tapped),
                ("Island", A, Zone::Hand, false),
                ("Forest", A, Zone::Hand, false),
                ("Kalonian Tusker", A, Zone::Hand, false),
                ("Plains", A, Zone::Library, false),
            ],
        );
        let mut pilot = Policy::with_version(A, 17, PolicyVersion::V20);
        pilot.enable_decision_trace();
        game.submit_pilot(A, &mut pilot).unwrap().unwrap();
        let trace = pilot.take_decision_trace().unwrap();
        assert_eq!(
            trace.offers[trace.chosen_index].reason == "land_unlocks_development",
            tapped
        );
        let view = game.observe(Viewer::Seat(A)).unwrap();
        let tusker = view
            .player(A)
            .unwrap()
            .hand
            .iter()
            .find(|c| c.name.as_deref() == Some("Kalonian Tusker"))
            .unwrap();
        act(
            &mut game,
            |a| matches!(a,Action::Cast{source,..} if *source==tusker.reference),
            None,
        );
        settle(&mut game, Target::Player { seat: B });
        assert!(
            game.observe(Viewer::Seat(A))
                .unwrap()
                .player(A)
                .unwrap()
                .battlefield
                .iter()
                .any(|c| c.name.as_deref() == Some("Kalonian Tusker"))
        );
    }
}

#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn color_pilot_unlocks_an_actual_cast_and_ignores_opponent_hands() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for (first, second, spell) in [
        ("Swamp", "Forest", "Fyndhorn Elves"),
        ("Island", "Plains", "Segovian Angel"),
        ("Mountain", "Forest", "Llanowar Elves"),
    ] {
        for owner in [A, B] {
            let mut game = pressure_fixture(
                [40; 4],
                &[
                    (first, A, Zone::Hand, false),
                    (second, A, Zone::Hand, false),
                    (spell, owner, Zone::Hand, false),
                    ("Island", A, Zone::Library, false),
                ],
            );
            let before = game.observe(Viewer::Seat(A)).unwrap();
            let mut pilot = Policy::with_version(A, 17, PolicyVersion::V20);
            pilot.enable_decision_trace();
            let (cmd, _, d) = game.submit_pilot_recorded(A, &mut pilot).unwrap().unwrap();
            let trace = pilot.take_decision_trace().unwrap();
            let reason = trace.offers[trace.chosen_index].reason;
            assert_eq!(reason == "land_unlocks_development", owner == A, "{spell}");
            assert_eq!(cmd.offer_id, d.offers[trace.chosen_index].id);
            if owner == B {
                assert!(
                    !trace
                        .offers
                        .iter()
                        .any(|o| o.reason == "land_unlocks_development")
                );
                continue;
            }
            let Action::PlayLand { source } = d.offers[trace.chosen_index].action else {
                panic!("expected land")
            };
            assert_eq!(
                before.visible_card(source).unwrap().name.as_deref(),
                Some(second)
            );
            let after = game.observe(Viewer::Seat(A)).unwrap();
            let to_cast = after
                .player(A)
                .unwrap()
                .hand
                .iter()
                .find(|c| c.name.as_deref() == Some(spell))
                .unwrap()
                .reference;
            act(
                &mut game,
                |a| matches!(a,Action::Cast{source,..} if *source==to_cast),
                None,
            );
            settle(&mut game, Target::Player { seat: B });
            let end = game.observe(Viewer::Seat(A)).unwrap();
            let board = &end.player(A).unwrap().battlefield;
            assert!(board.iter().any(|c| c.name.as_deref() == Some(spell)));
            assert!(
                board
                    .iter()
                    .any(|c| c.name.as_deref() == Some(second) && c.tapped)
            );
        }
    }
}

#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn equipment_can_make_commander_damage_lethal_without_confusing_an_ordinary_creature() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    let raw = std::fs::read(std::env::var_os("NP_SIM_ROSTER_PACK").unwrap()).unwrap();
    let catalog =
        Arc::new(Catalog::from_json_for(&raw, CapabilityProfile::CommanderReview).unwrap());
    let commander = "Yargle and Multani";
    for (designated, guarded, version, expected) in [
        (true, false, PolicyVersion::V22, commander),
        (true, false, PolicyVersion::V20, "Dusk Imp"),
        (false, false, PolicyVersion::V22, "Dusk Imp"),
        (true, true, PolicyVersion::V22, "Dusk Imp"),
    ] {
        let mut cards = Vec::new();
        let mut add = |name: &str, owner, commander| {
            cards.push(FixtureCard {
                definition: catalog.cards().find(|c| c.name == name).unwrap().id.clone(),
                owner,
                controller: owner,
                zone: Zone::Battlefield,
                tapped: false,
                commander,
            })
        };
        add(commander, A, designated);
        add("Dusk Imp", A, false);
        add("Greatsword", A, false);
        for _ in 0..3 {
            add("Forest", A, false);
        }
        if guarded {
            for defender in [B, SeatId(2), SeatId(3)] {
                add("Ancient Crab", defender, false);
            }
        }
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: "commander-gear".into(),
                seed: 44,
                first_player: A,
                config: GameConfig::default(),
                players: (0..4)
                    .map(|i| FixturePlayer {
                        label: format!("P{i}"),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        let mut pilot = Policy::with_version(A, 44, version);
        pilot.enable_decision_trace();
        let before = game.snapshot();
        let (cmd, events, _) = game.submit_pilot_recorded(A, &mut pilot).unwrap().unwrap();
        let trace = pilot.take_decision_trace().unwrap();
        assert_eq!(
            trace.offers[trace.chosen_index].reason == "equip_commander_lethal",
            expected == commander
        );
        let mut restored = Game::restore(catalog.clone(), before).unwrap();
        assert_eq!(
            serde_json::to_value(restored.submit(&cmd).unwrap()).unwrap(),
            serde_json::to_value(events).unwrap()
        );
        for path in [&mut game, &mut restored] {
            settle(path, Target::Player { seat: B });
        }
        assert_eq!(game.snapshot(), restored.snapshot());
        let view = game.observe(Viewer::Seat(A)).unwrap();
        let board = &view.player(A).unwrap().battlefield;
        let recipient = board
            .iter()
            .find(|c| c.name.as_deref() == Some(expected))
            .unwrap();
        let sword = board
            .iter()
            .find(|c| c.name.as_deref() == Some("Greatsword"))
            .unwrap();
        assert_eq!(sword.attached_to, Some(recipient.reference));
        assert_eq!(board.iter().filter(|c| c.tapped).count(), 3);
        if expected == commander {
            assert_eq!(recipient.power, Some(21));
            for _ in 0..48 {
                if game.trusted_state().players().iter().any(|p| !p.in_game) {
                    break;
                }
                let actor = game.decision_owner().unwrap();
                if actor == A {
                    game.submit_pilot(actor, &mut pilot).unwrap().unwrap();
                } else {
                    act(&mut game, |a| *a == Action::Pass, None);
                }
            }
            let lost = game
                .trusted_state()
                .players()
                .iter()
                .find(|p| !p.in_game)
                .unwrap();
            assert!(lost.life > 0);
            assert!(lost.commander_damage.values().any(|v| *v == 21));
        }
    }
}

#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn resource_pilot_prices_a_mana_source_using_only_its_own_visible_hand() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for (owner, version, expected) in [
        (A, PolicyVersion::V15, "activate_draw_low_hand"),
        (A, PolicyVersion::V17, "pass"),
        (B, PolicyVersion::V17, "activate_draw_low_hand"),
        (A, PolicyVersion::V19, "pass"),
        (B, PolicyVersion::V19, "activate_draw_low_hand"),
    ] {
        let mut game = pressure_fixture(
            [40; 4],
            &[
                ("Mountain", A, Zone::Battlefield, false),
                ("Mountain", A, Zone::Battlefield, false),
                ("Mountain", A, Zone::Battlefield, false),
                ("Mind Stone", A, Zone::Battlefield, false),
                ("Charging Monstrosaur", owner, Zone::Hand, false),
                ("Mountain", A, Zone::Library, false),
                ("Mountain", A, Zone::Library, false),
            ],
        );
        let mut pilot = Policy::with_version(A, 17, version);
        pilot.enable_decision_trace();
        let (_, _, issued) = game.submit_pilot_recorded(A, &mut pilot).unwrap().unwrap();
        let trace = pilot.take_decision_trace().unwrap();
        assert_eq!(trace.offers[trace.chosen_index].reason, expected);
        if expected == "pass" {
            assert_eq!(issued.offers[trace.chosen_index].action, Action::Pass);
            assert!(
                trace
                    .offers
                    .iter()
                    .any(|o| o.reason == "retain_mana_for_visible_spell")
            );
        }
        let after = game.observe(Viewer::Seat(A)).unwrap();
        let actor = after.player(A).unwrap();
        assert_eq!(
            actor
                .battlefield
                .iter()
                .any(|c| c.name.as_deref() == Some("Mind Stone")),
            expected == "pass"
        );
        assert_eq!(after.stack.len(), usize::from(expected != "pass"));
        assert!(after.player(B).unwrap().hand.is_empty());
    }
}

#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn initiative_counts_trigger_and_combat_bonus_separately() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for (life, control, lethal) in [(6, A, true), (7, A, false), (6, B, false)] {
        let mut game = pressure_fixture(
            [40, life, 40, 40],
            &[
                (
                    "Torbran, Thane of Red Fell",
                    control,
                    Zone::Battlefield,
                    true,
                ),
                ("Raging Goblin", A, Zone::Battlefield, false),
                ("Raid Bombardment", A, Zone::Battlefield, false),
            ],
        );
        for _ in 0..32 {
            let actor = game.decision_owner().unwrap();
            if game
                .observe(Viewer::Seat(actor))
                .unwrap()
                .decision
                .unwrap()
                .offers
                .iter()
                .any(|o| o.action == Action::DeclareAttackers)
            {
                break;
            }
            act(&mut game, |a| *a == Action::Pass, None);
        }
        let mut pilot = Policy::with_version(A, 17, PolicyVersion::V10);
        pilot.enable_decision_trace();
        game.submit_pilot(A, &mut pilot).unwrap().unwrap();
        let trace = pilot.take_decision_trace().unwrap();
        assert_eq!(
            trace
                .details
                .iter()
                .any(|d| d.selected && d.reason == "coordinated_lethal"),
            lethal,
            "{trace:?}"
        );
        for _ in 0..64 {
            let actor = game.decision_owner().unwrap();
            let v = game.observe(Viewer::Seat(actor)).unwrap();
            if v.player(B).unwrap().eliminated
                || v.turn.step == _np_rules_native::game::scheduler::Step::EndCombat
            {
                break;
            }
            let d = v.decision.unwrap();
            if d.offers.iter().any(|o| o.action == Action::Pass) {
                act(&mut game, |a| *a == Action::Pass, None);
            } else {
                act(&mut game, |a| *a == Action::DeclareBlockers, None);
            }
        }
        let v = game.observe(Viewer::Seat(A)).unwrap();
        let b = v.player(B).unwrap();
        assert_eq!(b.eliminated, lethal);
        assert_eq!(b.life, life - if control == A { 6 } else { 2 });
    }
}

// A two-point attacker can divide 1 + 1. An active additive replacement
// on each recipient turns that into 3 + 3. A two-body trade can lose both.
#[test]
#[ignore = "requires the reviewed V2 roster pack"]
fn adaptive_distinguishes_amplified_split_damage_at_blocks() {
    use _np_rules_native::game::combat::declaration_slot_id;
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for (preset, life, blocks) in [
        (PolicyVersion::V12, 40, 2),
        (PolicyVersion::V13, 40, 0),
        (PolicyVersion::V13, 3, 2),
    ] {
        let mut game = pressure_fixture(
            [40, life, 40, 40],
            &[
                ("Torbran, Thane of Red Fell", A, Zone::Battlefield, false),
                ("Goblin Assailant", B, Zone::Battlefield, false),
                ("Falkenrath Reaver", B, Zone::Battlefield, false),
            ],
        );
        for _ in 0..40 {
            let who = game.decision_owner().unwrap();
            let v = game.observe(Viewer::Seat(who)).unwrap();
            let d = v.decision.as_ref().unwrap();
            if d.offers.iter().any(|o| o.action == Action::DeclareBlockers) {
                break;
            }
            if let Some(attack) = d
                .offers
                .iter()
                .find(|o| o.action == Action::DeclareAttackers)
            {
                assert_eq!(who, A);
                let slot = declaration_slot_id(v.player(A).unwrap().battlefield[0].reference);
                let choice = ChoiceInput {
                    slot,
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: B },
                    }],
                };
                let cmd = Command {
                    pilot: who,
                    decision_id: d.id,
                    expected_revision: d.revision,
                    offer_id: attack.id,
                    selection: Selection {
                        choices: vec![choice],
                    },
                };
                game.submit(&cmd).unwrap();
            } else {
                act(&mut game, |a| *a == Action::Pass, None);
            }
        }
        assert_eq!(game.decision_owner(), Some(B));
        let before = game.snapshot();
        let pilot = Policy::with_version(B, 17, PolicyVersion::V8);
        let (forecast, _, _) = game.preview_ranker(B, &pilot, preset).unwrap().unwrap();
        assert_eq!(game.snapshot(), before);
        let mut actual = pilot.fork_for_comparison(preset).unwrap();
        let (cmd, _, d) = game.submit_pilot_recorded(B, &mut actual).unwrap().unwrap();
        assert!(d.offers.iter().any(|o| o.action == Action::DeclareBlockers));
        assert_eq!(cmd, forecast);
        assert_eq!(cmd.selection.choices.len(), blocks, "{preset:?} at {life}");
    }
}
