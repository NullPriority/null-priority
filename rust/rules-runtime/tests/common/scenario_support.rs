#![allow(dead_code)]
#![cfg(feature = "native-game")]

//! Shared fixtures, command helpers, rollback assertions, hidden-info privacy
//! sentinel checks, and cold JSON save/reopen checks for native `rules-runtime`
//! integration tests (Rust counterpart to `tests/mechanic_suite_support.py`).

use _np_rules_native::game::state::{
    Card, Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Snapshot, Zone,
};
use _np_rules_native::game::view::{CardView, Observation, browser};
use _np_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Decision, Error, ErrorCode, Selection, Target,
    Transition, Viewer,
};
use _np_rules_native::game::{Catalog, Game};
use ring::digest::{SHA256, digest};
use serde_json::{Value, json};
use std::collections::BTreeSet;
use std::sync::Arc;

const MAX_EVENT_PAGES: usize = 25;
const EVENT_PAGE_LIMIT: usize = 200;

/// Constructs a `FixturePlayer` with the given label and starting life.
pub fn player(label: impl Into<String>, life: i32) -> FixturePlayer {
    FixturePlayer {
        label: label.into(),
        life,
    }
}

/// Constructs `count` seats labeled `"A"`, `"B"`, ... with the given starting life.
pub fn players(count: usize, life: i32) -> Vec<FixturePlayer> {
    assert!((2..=6).contains(&count), "seat count {count} must be in 2..=6");
    (0..count)
        .map(|index| player(((b'A' + index as u8) as char).to_string(), life))
        .collect()
}

/// Constructs an untapped, non-commander `FixtureCard` controlled by its owner.
pub fn card(definition: impl Into<String>, owner: SeatId, zone: Zone) -> FixtureCard {
    card_with(definition, owner, owner, zone, false, false)
}

/// Constructs a tapped, non-commander `FixtureCard` controlled by its owner.
pub fn tapped_card(definition: impl Into<String>, owner: SeatId, zone: Zone) -> FixtureCard {
    card_with(definition, owner, owner, zone, true, false)
}

/// Constructs an untapped commander `FixtureCard` controlled by its owner.
pub fn commander(definition: impl Into<String>, owner: SeatId, zone: Zone) -> FixtureCard {
    card_with(definition, owner, owner, zone, false, true)
}

/// Constructs a `FixtureCard` with all fields specified explicitly.
pub fn card_with(
    definition: impl Into<String>,
    owner: SeatId,
    controller: SeatId,
    zone: Zone,
    tapped: bool,
    commander: bool,
) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner,
        controller,
        zone,
        tapped,
        commander,
    }
}

/// Builds a `Fixture` from concise arguments.
pub fn build_fixture(
    game_id: impl Into<String>,
    seed: u64,
    first_player: SeatId,
    config: GameConfig,
    players: Vec<FixturePlayer>,
    cards: Vec<FixtureCard>,
) -> Fixture {
    Fixture {
        game_id: game_id.into(),
        seed,
        first_player,
        config,
        players,
        cards,
    }
}

/// Verifies every card definition exists in `catalog` and starts a checked fixture game.
pub fn start_fixture(catalog: Arc<Catalog>, fixture: Fixture) -> Game {
    for card in &fixture.cards {
        assert!(
            catalog.card(&card.definition).is_some(),
            "missing catalog card definition {}",
            card.definition
        );
    }
    Game::from_checked_fixture(catalog, fixture).expect("start checked native fixture")
}

/// Returns a deterministic unique privacy sentinel string matching `mechanic_suite_support.py`.
pub fn make_unique_sentinel(slug: &str, tag: &str) -> String {
    let normalize = |raw: &str| {
        raw.chars()
            .map(|ch| {
                if ch.is_ascii_alphanumeric() {
                    ch.to_ascii_lowercase()
                } else {
                    '-'
                }
            })
            .collect::<String>()
            .trim_matches('-')
            .to_owned()
    };
    format!("sentinel-{}-{}-9a7f3c2e", normalize(slug), normalize(tag))
}

/// Returns a seat-scoped observation.
pub fn observe(game: &Game, pilot: SeatId) -> Observation {
    game.observe(Viewer::Seat(pilot))
        .expect("player-scoped observation")
}

/// Returns a spectator observation and asserts no decision is exposed.
pub fn spectator_view(game: &Game) -> Observation {
    let observation = game
        .observe(Viewer::Spectator)
        .expect("spectator observation");
    assert!(
        observation.decision.is_none(),
        "spectator observation unexpectedly exposed a decision"
    );
    observation
}

/// Asserts `actor` owns the current decision and returns it.
pub fn current_decision(game: &Game, actor: SeatId) -> Decision {
    assert_eq!(
        game.decision_owner(),
        Some(actor),
        "expected decision owner {actor:?}"
    );
    observe(game, actor)
        .decision
        .expect("visible actor decision")
}

/// Finds the first visible `ObjectRef` matching `definition` in `seat`'s `zone`.
pub fn zone_object(game: &Game, seat: SeatId, zone: Zone, definition: &str) -> ObjectRef {
    let view = observe(game, seat);
    let player = view.player(seat).expect("known seat");
    let cards = match zone {
        Zone::Hand => &player.hand,
        Zone::Battlefield => &player.battlefield,
        Zone::Graveyard => &player.graveyard,
        Zone::Exile => &player.exile,
        Zone::Command => &player.command,
        _ => panic!("unsupported test-visible zone {zone:?}"),
    };
    cards
        .iter()
        .find(|card| card.definition.as_deref() == Some(definition))
        .unwrap_or_else(|| panic!("card {definition} missing from {zone:?} for {seat:?}"))
        .reference
}

/// Builds a `ChoiceInput` with one or more values.
pub fn choice(slot: impl Into<String>, values: Vec<ChoiceValue>) -> ChoiceInput {
    ChoiceInput {
        slot: slot.into(),
        values,
    }
}

/// Builds a single-value `ChoiceInput`.
pub fn choice_one(slot: impl Into<String>, value: ChoiceValue) -> ChoiceInput {
    choice(slot, vec![value])
}

/// Returns the first offered legal `Command` for `actor` matching `predicate`, if any.
pub fn find_command_matching(
    game: &Game,
    actor: SeatId,
    predicate: impl Fn(&Action) -> bool,
) -> Option<Command> {
    if game.decision_owner() != Some(actor) {
        return None;
    }
    let decision = observe(game, actor).decision?;
    let offer = decision
        .offers
        .iter()
        .find(|offer| predicate(&offer.action))?;
    Some(Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection::default(),
    })
}

/// Builds a legal `Command` with an empty selection matching `predicate`, panicking if absent.
pub fn command_matching(
    game: &Game,
    actor: SeatId,
    predicate: impl Fn(&Action) -> bool,
) -> Command {
    command_matching_with_selection(game, actor, predicate, Selection::default())
}

/// Builds a legal `Command` with the provided `Selection` matching `predicate`.
pub fn command_matching_with_selection(
    game: &Game,
    actor: SeatId,
    predicate: impl Fn(&Action) -> bool,
    selection: Selection,
) -> Command {
    let decision = current_decision(game, actor);
    let offer = decision
        .offers
        .iter()
        .find(|offer| predicate(&offer.action))
        .unwrap_or_else(|| panic!("expected action missing from {:?}", decision.offers));
    Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection,
    }
}

/// Submits a legal `Command` and asserts the authoritative revision incremented by one.
pub fn submit_legal(game: &mut Game, command: &Command) -> Transition {
    let transition = game.submit(command).expect("legal native game command");
    assert_eq!(
        transition.revision,
        command.expected_revision + 1,
        "transition revision must advance by exactly 1"
    );
    transition
}

/// Submits a legal `Command` and appends it to `accepted` for replay tests.
pub fn submit_legal_and_record(
    game: &mut Game,
    accepted: &mut Vec<Command>,
    command: Command,
) -> Transition {
    let transition = submit_legal(game, &command);
    accepted.push(command);
    transition
}

/// Submits `Action::Pass` for `actor`.
pub fn pass_priority(game: &mut Game, actor: SeatId) -> Transition {
    let cmd = command_matching(game, actor, |action| matches!(action, Action::Pass));
    submit_legal(game, &cmd)
}

/// Passes priority around all live seats starting at `first`, asserting the step
/// and stack height remain unchanged until the final live seat passes.
pub fn pass_round(game: &mut Game, first: SeatId) -> Transition {
    let total = u16::try_from(game.trusted_state().players().len())
        .expect("seat count fits in u16");
    let initial_step = spectator_view(game).turn.step;
    let stack_height = spectator_view(game).stack.len();
    let live: Vec<SeatId> = (0..total)
        .map(|offset| SeatId((first.0 + offset) % total))
        .filter(|seat| {
            game.trusted_state()
                .player(*seat)
                .is_ok_and(|player| player.in_game)
        })
        .collect();
    assert!(!live.is_empty(), "cannot pass a round with no live seats");
    for seat in &live[..live.len() - 1] {
        pass_priority(game, *seat);
        let view = spectator_view(game);
        assert_eq!(view.turn.step, initial_step);
        assert_eq!(view.stack.len(), stack_height);
    }
    pass_priority(game, *live.last().expect("at least one live seat"))
}

fn write_canonical_json(value: &Value, bytes: &mut Vec<u8>) {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, value)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key).expect("encode key");
                bytes.push(b':');
                write_canonical_json(value, bytes);
            }
            bytes.push(b'}');
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, value) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                write_canonical_json(value, bytes);
            }
            bytes.push(b']');
        }
        _ => serde_json::to_writer(bytes, value).expect("encode scalar"),
    }
}

/// Computes the canonical sorted-key JSON SHA-256 hex digest matching `game_differential.rs`.
pub fn canonical_sha256_hex(value: &Value) -> String {
    use std::fmt::Write as _;
    let mut bytes = Vec::new();
    write_canonical_json(value, &mut bytes);
    let mut hex = String::with_capacity(64);
    for byte in digest(&SHA256, &bytes).as_ref() {
        write!(hex, "{byte:02x}").expect("format digest");
    }
    hex
}

/// Computes the canonical SHA-256 hash of `game`'s authoritative snapshot.
pub fn authoritative_state_hash(game: &Game) -> String {
    let snapshot_value = serde_json::to_value(game.snapshot()).expect("serialize snapshot");
    canonical_sha256_hex(&snapshot_value)
}

/// Serializes `game`'s authoritative snapshot to JSON bytes.
pub fn snapshot_bytes(game: &Game) -> Vec<u8> {
    serde_json::to_vec(&game.snapshot()).expect("encode snapshot")
}

/// Submits an invalid command, asserts it fails with `expected_code`, and verifies
/// both `authoritative_state_hash` and raw snapshot bytes remain completely unchanged.
pub fn assert_rejected_unchanged(
    game: &mut Game,
    command: &Command,
    expected_code: ErrorCode,
) -> Error {
    let before_hash = authoritative_state_hash(game);
    let before_bytes = snapshot_bytes(game);
    let error = game
        .submit(command)
        .expect_err("expected invalid command to be rejected");
    assert_eq!(
        error.code, expected_code,
        "unexpected error code for rejected command: {error}"
    );
    assert_eq!(
        authoritative_state_hash(game),
        before_hash,
        "authoritative_state_hash mutated after rejected command"
    );
    assert_eq!(
        snapshot_bytes(game),
        before_bytes,
        "rollback changed authoritative snapshot bytes"
    );
    error
}

/// Asserts a command is rejected with `ErrorCode::StaleRevision` without mutating state.
pub fn assert_stale_rejected_unchanged(game: &mut Game, stale: &Command) -> Error {
    assert_rejected_unchanged(game, stale, ErrorCode::StaleRevision)
}

/// Clones `valid` with `foreign_pilot` and asserts rejection with `ErrorCode::ForeignPilot`
/// without mutating authoritative state.
pub fn assert_foreign_pilot_rejected_unchanged(
    game: &mut Game,
    valid: &Command,
    foreign_pilot: SeatId,
) -> Error {
    let mut forged = valid.clone();
    forged.pilot = foreign_pilot;
    assert_rejected_unchanged(game, &forged, ErrorCode::ForeignPilot)
}

fn collect_json_strings(value: &Value, out: &mut BTreeSet<String>) {
    match value {
        Value::String(text) => {
            out.insert(text.clone());
        }
        Value::Array(items) => {
            for item in items {
                collect_json_strings(item, out);
            }
        }
        Value::Object(map) => {
            for item in map.values() {
                collect_json_strings(item, out);
            }
        }
        _ => {}
    }
}

fn collect_event_page_strings(game: &Game, viewer: Viewer) -> BTreeSet<String> {
    let mut strings = BTreeSet::new();
    let mut after = 0_u64;
    for _ in 0..MAX_EVENT_PAGES {
        let page = game
            .event_page(viewer, after, EVENT_PAGE_LIMIT, false, None)
            .expect("scoped event page");
        let value = serde_json::to_value(&page).expect("serialize event page");
        collect_json_strings(&value, &mut strings);
        let has_more = value
            .get("has_more")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        let next_after = value.get("next_after").and_then(Value::as_u64);
        match (has_more, next_after) {
            (true, Some(next)) if next > after => after = next,
            _ => break,
        }
    }
    strings
}

fn visible_public_refs(view: &Observation) -> BTreeSet<String> {
    let mut refs = BTreeSet::new();
    for player in &view.players {
        for card in player
            .hand
            .iter()
            .chain(&player.known_library_top)
            .chain(&player.battlefield)
            .chain(&player.graveyard)
            .chain(&player.exile)
            .chain(&player.command)
        {
            refs.insert(card.public_ref.clone());
        }
    }
    refs
}

fn snapshot_library_knowledge_allows(snapshot_json: &Value, card: &Card, viewer: SeatId) -> bool {
    let key = card.id.0.to_string();
    snapshot_json
        .get("state")
        .and_then(|state| state.get("library_knowledge"))
        .and_then(|knowledge| knowledge.get(&key))
        .is_some_and(|entry| {
            entry.get("viewer").and_then(Value::as_u64) == Some(u64::from(viewer.0))
                && entry.get("incarnation").and_then(Value::as_u64)
                    == Some(u64::from(card.incarnation))
        })
}

fn is_library_advice_candidate(view: &Observation, reference: ObjectRef) -> bool {
    view.library_advice().is_some_and(|advice| {
        advice.options.iter().any(|candidate| {
            matches!(
                candidate.issued,
                ChoiceValue::Target {
                    target: Target::Object { object }
                } if object == reference
            )
        })
    })
}

fn assert_no_hidden_card_leaks_for_viewer(
    game: &Game,
    snapshot_json: &Value,
    viewer_label: &str,
    viewer_req: Viewer,
    effective_seat: Option<SeatId>,
    view: &Observation,
) {
    let state = game.trusted_state();
    let decision_owner = game.decision_owner();
    let viewer_refs = visible_public_refs(view);
    let event_strings = collect_event_page_strings(game, viewer_req);
    let mut decision_strings = BTreeSet::new();
    if let Some(decision) = &view.decision {
        let decision_json = serde_json::to_value(decision).expect("serialize decision");
        collect_json_strings(&decision_json, &mut decision_strings);
    }

    for owner in state.players() {
        let observed_owner = view.player(owner.id).expect("observed player row");
        assert_eq!(
            observed_owner.hand_count,
            state.objects_in(owner.id, Zone::Hand).len(),
            "{viewer_label}: hand_count mismatch for {:?}",
            owner.id
        );
        assert_eq!(
            observed_owner.library_count,
            state.objects_in(owner.id, Zone::Library).len(),
            "{viewer_label}: library_count mismatch for {:?}",
            owner.id
        );
    }

    let all_players_count = state.players().len();
    for card in state.cards() {
        let public_revealed = all_players_count > 0
            && state
                .players()
                .iter()
                .all(|player| card.revealed_to.contains(&player.id));
        let authorized = public_revealed
            || effective_seat.is_some_and(|seat| {
                card.revealed_to.contains(&seat)
                    || card.known_to.contains(&seat)
                    || (card.zone == Zone::Library
                        && (snapshot_library_knowledge_allows(snapshot_json, card, seat)
                            || (decision_owner == Some(seat)
                                && is_library_advice_candidate(view, card.reference()))))
                    || (!card.face_down && card.zone == Zone::Hand && card.owner == seat)
                    || (card.face_down
                        && card.zone == Zone::Battlefield
                        && card.controller == seat)
            });
        if authorized {
            continue;
        }

        let reference = card.reference();
        match card.zone {
            Zone::Hand => {
                assert!(
                    view.visible_card(reference).is_none(),
                    "{viewer_label}: leaked private hand object {reference:?} owned by {:?}",
                    card.owner
                );
                assert!(
                    !viewer_refs.contains(&card.public_ref),
                    "{viewer_label}: leaked private hand public_ref {} owned by {:?}",
                    card.public_ref,
                    card.owner
                );
                assert!(
                    !event_strings.contains(&card.public_ref),
                    "{viewer_label}: event page leaked private hand public_ref {}",
                    card.public_ref
                );
                assert!(
                    !decision_strings.contains(&card.public_ref),
                    "{viewer_label}: decision leaked private hand public_ref {}",
                    card.public_ref
                );
            }
            Zone::Library => {
                let owner_view = view.player(card.owner).expect("library owner view");
                assert!(
                    !owner_view
                        .known_library_top
                        .iter()
                        .any(|row| row.reference == reference || row.public_ref == card.public_ref),
                    "{viewer_label}: leaked library card {reference:?} ({}) in known_library_top",
                    card.public_ref
                );
                assert!(
                    view.visible_card(reference).is_none(),
                    "{viewer_label}: leaked library object {reference:?}"
                );
                assert!(
                    !viewer_refs.contains(&card.public_ref),
                    "{viewer_label}: leaked library public_ref {}",
                    card.public_ref
                );
                assert!(
                    !event_strings.contains(&card.public_ref),
                    "{viewer_label}: event page leaked library public_ref {}",
                    card.public_ref
                );
                assert!(
                    !decision_strings.contains(&card.public_ref),
                    "{viewer_label}: decision leaked library public_ref {}",
                    card.public_ref
                );
            }
            _ => {}
        }

        if card.face_down {
            if let Some(shown) = view.visible_card(reference) {
                assert!(
                    shown.definition.is_none(),
                    "{viewer_label}: leaked face-down definition for {reference:?} in {:?}",
                    card.zone
                );
                assert!(
                    shown.name.is_none(),
                    "{viewer_label}: leaked face-down name for {reference:?} in {:?}",
                    card.zone
                );
            }
            if card.zone == Zone::Stack {
                for entry in &view.stack {
                    if entry.source == Some(reference) {
                        assert!(
                            entry.definition.is_none(),
                            "{viewer_label}: leaked face-down stack definition for {reference:?}"
                        );
                    }
                }
            }
        }
    }
}

/// Checks hidden-information privacy sentinels across every seat and the spectator:
/// private hands, face-down card identities, and unknown library cards do not leak,
/// non-actors receive no decisions/library advice, and eliminated seats (`in: 0`)
/// downgrade to `Viewer::Spectator` and lose private hand access.
pub fn assert_privacy_invariants(game: &Game) {
    let state = game.trusted_state();
    let snapshot_json = serde_json::to_value(game.snapshot()).expect("serialize snapshot");
    let decision_owner = game.decision_owner();

    let spectator = spectator_view(game);
    assert_eq!(spectator.viewer, Viewer::Spectator);
    assert!(
        spectator.library_advice().is_none(),
        "spectator received library advice"
    );
    assert_no_hidden_card_leaks_for_viewer(
        game,
        &snapshot_json,
        "spectator",
        Viewer::Spectator,
        None,
        &spectator,
    );

    for player in state.players() {
        let seat = player.id;
        let view = observe(game, seat);
        let label = format!("seat:{}({})", seat.0, player.label);
        let captured = browser::capture(&view).expect("browser capture from observation");

        if !player.in_game {
            assert_eq!(
                view.viewer,
                Viewer::Spectator,
                "{label}: eliminated seat must project as Viewer::Spectator"
            );
            assert!(
                view.decision.is_none(),
                "{label}: eliminated seat received a decision"
            );
            assert!(
                view.library_advice().is_none(),
                "{label}: eliminated seat received library advice"
            );
            assert!(
                view.player(seat).expect("eliminated seat row").eliminated,
                "{label}: eliminated flag must be true"
            );
            let player_row = captured
                .get("state")
                .and_then(|s| s.get("players"))
                .and_then(|p| p.get(&player.label))
                .unwrap_or_else(|| panic!("{label}: missing player row in browser capture"));
            assert_eq!(
                player_row.get("in").and_then(Value::as_u64),
                Some(0),
                "{label}: eliminated seat must project in: 0"
            );
            assert!(
                player_row.get("hand").is_none(),
                "{label}: eliminated seat retained private hand key in browser capture"
            );
            assert_no_hidden_card_leaks_for_viewer(
                game,
                &snapshot_json,
                &label,
                Viewer::Seat(seat),
                None,
                &view,
            );
        } else {
            assert_eq!(view.viewer, Viewer::Seat(seat));
            if decision_owner != Some(seat) {
                assert!(
                    view.decision.is_none(),
                    "{label}: non-actor seat received a decision"
                );
                assert!(
                    view.library_advice().is_none(),
                    "{label}: non-actor seat received library advice"
                );
            }
            assert_no_hidden_card_leaks_for_viewer(
                game,
                &snapshot_json,
                &label,
                Viewer::Seat(seat),
                Some(seat),
                &view,
            );
        }
    }
}

/// Asserts a sentinel string does not appear in any listed viewer's serialized
/// observation, decision, or event pages (mirrors `mechanic_suite_support.py`).
pub fn assert_sentinel_hidden(game: &Game, sentinel: &str, hidden_from: &[Viewer]) {
    for &viewer in hidden_from {
        let view = game.observe(viewer).expect("viewer observation");
        let captured = browser::capture(&view).expect("browser capture");
        let mut strings = BTreeSet::new();
        collect_json_strings(&captured, &mut strings);
        if let Some(decision) = &view.decision {
            let decision_json = serde_json::to_value(decision).expect("serialize decision");
            collect_json_strings(&decision_json, &mut strings);
        }
        strings.extend(collect_event_page_strings(game, viewer));
        assert!(
            !strings.iter().any(|item| item.contains(sentinel)),
            "privacy sentinel {sentinel:?} leaked to {viewer:?}"
        );
    }
}

/// Produces a canonical set of legal offers and choice domains for `decision`.
pub fn legal_choice_set(decision: &Decision) -> BTreeSet<String> {
    let mut offers = BTreeSet::new();
    for offer in &decision.offers {
        let mut slots: Vec<Value> = offer
            .choices
            .iter()
            .map(|slot| {
                let mut options: Vec<String> = slot
                    .options
                    .iter()
                    .map(|value| {
                        let mut bytes = Vec::new();
                        write_canonical_json(
                            &serde_json::to_value(value).expect("encode option"),
                            &mut bytes,
                        );
                        String::from_utf8(bytes).expect("utf8 option")
                    })
                    .collect();
                options.sort();
                json!({
                    "id": slot.id,
                    "min": slot.min,
                    "max": slot.max,
                    "options": options,
                })
            })
            .collect();
        slots.sort_by(|left, right| left["id"].as_str().cmp(&right["id"].as_str()));
        let mut bytes = Vec::new();
        write_canonical_json(
            &json!({
                "action": offer.action,
                "choices": slots,
            }),
            &mut bytes,
        );
        offers.insert(String::from_utf8(bytes).expect("utf8 offer"));
    }
    offers
}

fn card_view_digest(card: &CardView) -> Value {
    let mut protection: Vec<String> = card.protection.iter().map(|p| format!("{p:?}")).collect();
    protection.sort();
    json!({
        "reference": card.reference,
        "public_ref": card.public_ref,
        "definition": card.definition,
        "name": card.name,
        "owner": card.owner,
        "controller": card.controller,
        "tapped": card.tapped,
        "face_down": card.face_down,
        "card_types": card.card_types,
        "power": card.power,
        "toughness": card.toughness,
        "keywords": card.keywords,
        "colors": card.colors,
        "protection": protection,
    })
}

/// Builds a canonical JSON digest of `view` for save/reopen and differential equality checks.
pub fn view_digest(view: &Observation) -> Value {
    let map_cards = |cards: &[CardView]| cards.iter().map(card_view_digest).collect::<Vec<_>>();
    json!({
        "viewer": view.viewer,
        "revision": view.revision,
        "event": view.event,
        "passes": view.passes,
        "turn": view.turn,
        "attacks": view.attacks,
        "blocks": view.blocks,
        "result": view.result,
        "decision_actor": view.decision.as_ref().map(|decision| decision.actor),
        "decision": view.decision,
        "stack": view.stack.iter().map(|item| json!({
            "id": item.id,
            "kind": format!("{:?}", item.kind),
            "controller": item.controller,
            "definition": item.definition,
            "name": item.name,
            "source": item.source,
            "targets": item.targets,
        })).collect::<Vec<_>>(),
        "players": view.players.iter().map(|player| json!({
            "seat": player.seat,
            "label": player.label,
            "life": player.life,
            "poison": player.poison,
            "energy": player.energy,
            "turns_begun": player.turns_begun,
            "land_plays_remaining": player.land_plays_remaining,
            "eliminated": player.eliminated,
            "mana": player.mana,
            "hand_count": player.hand_count,
            "library_count": player.library_count,
            "hand": map_cards(&player.hand),
            "known_library_top": map_cards(&player.known_library_top),
            "battlefield": map_cards(&player.battlefield),
            "graveyard": map_cards(&player.graveyard),
            "exile": map_cards(&player.exile),
            "command": map_cards(&player.command),
        })).collect::<Vec<_>>(),
    })
}

/// Cold-saves `game` to JSON bytes, reopens it through `Game::restore`, asserts exact
/// hash, raw bytes, decision owner, legal choice set, and per-viewer observation equality,
/// and returns the reopened `Game`.
pub fn assert_save_roundtrip_eq(catalog: Arc<Catalog>, game: &Game) -> Game {
    let before_hash = authoritative_state_hash(game);
    let before_bytes = snapshot_bytes(game);
    let decoded: Snapshot =
        serde_json::from_slice(&before_bytes).expect("decode snapshot JSON");
    let reopened = Game::restore(catalog, decoded).expect("restore game from snapshot JSON");

    assert_eq!(
        authoritative_state_hash(&reopened),
        before_hash,
        "cold JSON save/reopen authoritative_state_hash mismatch"
    );
    assert_eq!(
        snapshot_bytes(&reopened),
        before_bytes,
        "cold JSON save/reopen snapshot bytes mismatch"
    );
    assert_eq!(
        reopened.decision_owner(),
        game.decision_owner(),
        "cold JSON save/reopen decision_owner mismatch"
    );

    let seats = game.trusted_state().players().len();
    for seat_idx in 0..seats {
        let seat = SeatId(seat_idx as u16);
        let original_view = observe(game, seat);
        let reopened_view = observe(&reopened, seat);
        assert_eq!(
            view_digest(&reopened_view),
            view_digest(&original_view),
            "cold JSON save/reopen view mismatch for {seat:?}"
        );
        assert_eq!(
            reopened_view.decision.is_some(),
            original_view.decision.is_some(),
            "cold JSON save/reopen decision presence mismatch for {seat:?}"
        );
        if let (Some(orig_d), Some(reopened_d)) =
            (&original_view.decision, &reopened_view.decision)
        {
            assert_eq!(
                legal_choice_set(reopened_d),
                legal_choice_set(orig_d),
                "cold JSON save/reopen legal choice set mismatch for {seat:?}"
            );
            assert_eq!(
                reopened_d, orig_d,
                "cold JSON save/reopen decision mismatch for {seat:?}"
            );
        }
    }

    assert_eq!(
        view_digest(&spectator_view(&reopened)),
        view_digest(&spectator_view(game)),
        "cold JSON save/reopen spectator view mismatch"
    );
    reopened
}
