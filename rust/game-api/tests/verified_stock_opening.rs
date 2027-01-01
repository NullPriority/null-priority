#![cfg(feature = "native-game")]
//! Authentic Sram vs. Goreclaw stock duel replay and admission harness.
//!
//! Reference sealed capsule: `waves/sram-duel/replay-capsule-01/`
//! - `opening_input_sha256`: `ee176341129d43a647d79f39ca159d549c5c8465c3adef5eab5f30c893a5375f`
//! - `action_tape_sha256`: `645ed56e0d90a5a884714f696464cd76f7d26b1d103bea1caf4273b68f6c627c`
//! - Incomplete Catalog negative probe: `sram-probe-03/pack.json` (91/125 cards)
//!
//! Required environment variables for `#[ignore]` sealed-capsule tests:
//! - `NP_STOCK_DUEL_CAPSULE`: directory containing `opening-inputs.json`,
//!   `action-tape.json`, and `stock/`
//! - `NP_STOCK_DUEL_OPENING_SHA256`: approved lowercase SHA-256 hex for `opening-inputs.json`
//! - `NP_STOCK_DUEL_TAPE_SHA256`: approved lowercase SHA-256 hex for `action-tape.json`
//! - `NP_STOCK_DUEL_PACK`: path to strictly admitted Catalog JSON (exact two-deck
//!   pack for `stock_duel_opening_and_replay`, or incomplete pack such as
//!   `sram-probe-03/pack.json` for `stock_duel_missing_exact_registration_is_denied`)
//! - `NP_STOCK_DUEL_PACK_SHA256`: approved lowercase SHA-256 hex for `NP_STOCK_DUEL_PACK`
//!
//! Optional environment variables:
//! - `NP_STOCK_DUEL_EXPECT_PREFIX`: prefix length to replay (`2..=169`, default `169`)
//! - `NP_STOCK_DUEL_REPLAY_RECEIPT`: output path for pretty-printed `ReplayReport` JSON

use std::{collections::BTreeMap, fs, path::PathBuf, sync::Arc};

use _np_rules_native::game::{
    Catalog, Game, Viewer, combat,
    scheduler::{self, Step},
    state::{GameResult, ObjectRef, RegisteredCopy, SeatId, Snapshot},
    wire::{
        Action, ChoiceInput, ChoiceSlot, ChoiceValue, Command, Decision, DecisionKind, Offer,
        Selection, Target,
    },
};
use null_priority_game_api::{
    GameRecordDirectory,
    native_record::opening::{
        VerifiedStockOpeningInputs, open_verified_stock_opening,
        restore_verified_stock_opening_snapshot,
    },
};
use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

const EXPECTED_TRACE_LEN: usize = 169;
const EXPECTED_LATER_SHUFFLES: usize = 4;
const EXPECTED_FINAL_TURN: u64 = 18;
const PINNED_OPENING_INPUT_SHA256: &str =
    "ee176341129d43a647d79f39ca159d549c5c8465c3adef5eab5f30c893a5375f";
const PINNED_ACTION_TAPE_SHA256: &str =
    "645ed56e0d90a5a884714f696464cd76f7d26b1d103bea1caf4273b68f6c627c";

#[derive(Deserialize)]
struct ReplayTape {
    schema: u32,
    opening_input_sha256: String,
    physical_references: BTreeMap<String, Physical>,
    trace: Vec<StockDecision>,
}

#[derive(Clone, Copy, Deserialize, Eq, Ord, PartialEq, PartialOrd)]
struct Physical {
    seat: SeatId,
    copy: RegisteredCopy,
}

#[derive(Deserialize)]
struct StockDecision {
    revision: u64,
    turn: u64,
    actor: String,
    phase: String,
    step: String,
    kind: String,
    #[serde(flatten)]
    selected: StockOffer,
    choices: BTreeMap<String, Value>,
    legal_offers: Vec<StockOffer>,
}

#[derive(Deserialize)]
struct StockOffer {
    action: String,
    source: Option<String>,
    card: Option<String>,
    #[serde(alias = "from")]
    source_zone: Option<String>,
    ability: Option<String>,
}

struct Source {
    catalog: Arc<Catalog>,
    directory: GameRecordDirectory,
    opening: VerifiedStockOpeningInputs,
    tape: ReplayTape,
}

fn wrong_digest(expected: &str) -> String {
    if expected.starts_with('0') {
        "1".repeat(64)
    } else {
        "0".repeat(64)
    }
}

fn verify_opening_bundle(
    bytes: &[u8],
    approved_sha256: &str,
) -> Result<(VerifiedStockOpeningInputs, Value), String> {
    let opening = VerifiedStockOpeningInputs::verify(bytes, approved_sha256)
        .map_err(|error| error.to_string())?;
    let bundle: Value = serde_json::from_slice(bytes).map_err(|error| error.to_string())?;
    Ok((opening, bundle))
}

fn verify_action_tape(
    bytes: &[u8],
    approved_tape_sha256: &str,
    approved_opening_sha256: &str,
) -> Result<ReplayTape, String> {
    if hex_digest(bytes) != approved_tape_sha256 {
        return Err("action tape sha256 mismatch".to_owned());
    }
    let tape: ReplayTape = serde_json::from_slice(bytes).map_err(|error| error.to_string())?;
    if tape.schema != 1 {
        return Err(format!("unexpected action tape schema {}", tape.schema));
    }
    if tape.opening_input_sha256 != approved_opening_sha256 {
        return Err("action tape opening_input_sha256 mismatch".to_owned());
    }
    if tape.trace.len() != EXPECTED_TRACE_LEN {
        return Err(format!(
            "expected {EXPECTED_TRACE_LEN} action tape commands, found {}",
            tape.trace.len()
        ));
    }
    Ok(tape)
}

fn verify_pack_bytes(bytes: &[u8], approved_pack_sha256: &str) -> Result<Arc<Catalog>, String> {
    if hex_digest(bytes) != approved_pack_sha256 {
        return Err("pack sha256 mismatch".to_owned());
    }
    Catalog::from_json(bytes)
        .map(Arc::new)
        .map_err(|error| error.to_string())
}

impl Source {
    fn read() -> Self {
        let capsule = PathBuf::from(
            std::env::var_os("NP_STOCK_DUEL_CAPSULE")
                .expect("NP_STOCK_DUEL_CAPSULE private capsule directory"),
        );
        let opening_digest = std::env::var("NP_STOCK_DUEL_OPENING_SHA256")
            .expect("NP_STOCK_DUEL_OPENING_SHA256 independently approved opening hash");
        let tape_digest = std::env::var("NP_STOCK_DUEL_TAPE_SHA256")
            .expect("NP_STOCK_DUEL_TAPE_SHA256 independently approved action tape hash");
        let bundle_bytes = fs::read(capsule.join("opening-inputs.json")).unwrap();
        let (opening, bundle) = verify_opening_bundle(&bundle_bytes, &opening_digest).unwrap();
        let mut corrupted = bundle_bytes.clone();
        corrupted.push(b'\n');
        assert!(verify_opening_bundle(&corrupted, &opening_digest).is_err());
        let directory =
            GameRecordDirectory::open(&capsule.join("stock"), bundle["game_id"].as_str().unwrap())
                .unwrap();
        let tape_bytes = fs::read(capsule.join("action-tape.json")).unwrap();
        assert!(
            verify_action_tape(&tape_bytes, &wrong_digest(&tape_digest), &opening_digest).is_err()
        );
        let tape = verify_action_tape(&tape_bytes, &tape_digest, &opening_digest).unwrap();
        let pack = std::env::var_os("NP_STOCK_DUEL_PACK")
            .expect("NP_STOCK_DUEL_PACK strictly admitted catalog pack");
        let pack_digest = std::env::var("NP_STOCK_DUEL_PACK_SHA256")
            .expect("NP_STOCK_DUEL_PACK_SHA256 independently approved pack hash");
        let pack_bytes = fs::read(pack).unwrap();
        assert!(verify_pack_bytes(&pack_bytes, &wrong_digest(&pack_digest)).is_err());
        let catalog = verify_pack_bytes(&pack_bytes, &pack_digest).unwrap();
        let mut other_source = bundle;
        other_source["final_state_hash"] = json!("0".repeat(64));
        let other_source = serde_json::to_vec(&other_source).unwrap();
        let other_source =
            VerifiedStockOpeningInputs::verify(&other_source, &hex_digest(&other_source)).unwrap();
        assert!(open_verified_stock_opening(&directory, catalog.clone(), &other_source).is_err());
        Self {
            catalog,
            directory,
            opening,
            tape,
        }
    }

    fn open(&self) -> Result<Game, String> {
        open_verified_stock_opening(&self.directory, self.catalog.clone(), &self.opening)
            .map_err(|error| error.to_string())
    }
}

#[test]
#[ignore = "requires sealed stock archive and strictly admitted exact registered decks"]
fn stock_duel_opening_and_replay() {
    let source = Source::read();
    let expected: usize = std::env::var("NP_STOCK_DUEL_EXPECT_PREFIX")
        .ok()
        .map(|value| value.parse().expect("expected prefix length"))
        .unwrap_or(EXPECTED_TRACE_LEN);
    let mut report = ReplayReport::default();
    let outcome = run(&source, expected, &mut report);
    report.first_divergence = outcome.err();
    if let Some(path) = std::env::var_os("NP_STOCK_DUEL_REPLAY_RECEIPT") {
        fs::write(path, serde_json::to_vec_pretty(&report).unwrap()).unwrap();
    }
    println!(
        "accepted {}, offer signature mismatches {}, later shuffles {}/{}, privacy checks {}, terminal {:?}",
        report.accepted.len(),
        report.offer_signature_mismatch_revisions.len(),
        report.verified_later_shuffles.len(),
        report.expected_later_shuffles,
        report.privacy_checks,
        report.terminal
    );
    assert!(
        report.first_divergence.is_none(),
        "{:?}",
        report.first_divergence
    );
    assert_eq!(report.accepted.len(), expected);
    assert_eq!(report.privacy_checks, expected);
    if expected == EXPECTED_TRACE_LEN {
        assert_eq!(report.expected_later_shuffles, EXPECTED_LATER_SHUFFLES);
        assert_eq!(
            report.verified_later_shuffles.len(),
            EXPECTED_LATER_SHUFFLES
        );
    }
}

#[test]
#[ignore = "requires the verified stock archive and a strictly loaded incomplete Catalog (e.g. sram-probe-03/pack.json 91/125)"]
fn stock_duel_missing_exact_registration_is_denied() {
    let source = Source::read();
    let error = source
        .open()
        .err()
        .expect("a Catalog with missing physical definitions cannot start the original duel");
    assert!(
        error.contains("ordered physical deck has no exact registration"),
        "genuine opening (e.g. sram-probe-03/pack.json 91/125) must reach exact registration admission: {error}"
    );
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
struct ShuffleBoundary {
    seat: SeatId,
    revision: u64,
    turn: u64,
    occurrence: u64,
}

#[derive(Default, Serialize)]
struct ReplayReport {
    accepted: Vec<Command>,
    offer_signature_mismatch_revisions: Vec<u64>,
    expected_later_shuffles: usize,
    verified_later_shuffles: Vec<ShuffleBoundary>,
    privacy_checks: usize,
    first_divergence: Option<String>,
    terminal: Option<GameResult>,
}

fn later_shuffles(snapshot: &Value) -> Result<Vec<ShuffleBoundary>, String> {
    let rows = snapshot["state"]["rng"]["stock_opening"]["proof"]["searches"]
        .as_array()
        .ok_or_else(|| "missing stock_opening search shuffle proof array".to_owned())?;
    rows.iter()
        .map(|row| {
            let seat: SeatId = serde_json::from_value(row["seat"].clone())
                .map_err(|error| format!("invalid search shuffle seat: {error}"))?;
            let revision = row["revision"]
                .as_u64()
                .ok_or_else(|| "missing search shuffle revision".to_owned())?;
            let turn = row["turn"]
                .as_u64()
                .ok_or_else(|| "missing search shuffle turn".to_owned())?;
            let occurrence = row["occurrence"]
                .as_u64()
                .ok_or_else(|| "missing search shuffle occurrence".to_owned())?;
            Ok(ShuffleBoundary {
                seat,
                revision,
                turn,
                occurrence,
            })
        })
        .collect()
}

fn shuffle_counts(snapshot: &Value) -> Result<[u64; 2], String> {
    let players = snapshot["state"]["players"]
        .as_array()
        .ok_or_else(|| "missing snapshot players array".to_owned())?;
    if players.len() != 2 {
        return Err(format!(
            "expected 2 players in snapshot, found {}",
            players.len()
        ));
    }
    let seat0 = players[0]["shuffle_count"]
        .as_u64()
        .ok_or_else(|| "missing seat 0 shuffle_count".to_owned())?;
    let seat1 = players[1]["shuffle_count"]
        .as_u64()
        .ok_or_else(|| "missing seat 1 shuffle_count".to_owned())?;
    Ok([seat0, seat1])
}

fn expected_shuffle_counts_at(
    shuffles: &[ShuffleBoundary],
    revision: u64,
) -> Result<[u64; 2], String> {
    let mut counts = [0u64; 2];
    for row in shuffles.iter().take_while(|row| row.revision <= revision) {
        let index = usize::from(row.seat.0);
        let slot = counts
            .get_mut(index)
            .ok_or_else(|| format!("search shuffle names invalid seat {}", row.seat.0))?;
        *slot = row.occurrence;
    }
    Ok(counts)
}

fn check_privacy_sentinels(game: &Game, actor: SeatId, revision: u64) -> Result<(), String> {
    let state = game.trusted_state();
    let is_publicly_revealed = |reference: ObjectRef| -> Result<bool, String> {
        let card = state.object(reference).map_err(|error| error.to_string())?;
        Ok(!state.players().is_empty()
            && state
                .players()
                .iter()
                .all(|player| card.revealed_to.contains(&player.id)))
    };
    let spectator = game
        .observe(Viewer::Spectator)
        .map_err(|error| error.to_string())?;
    if spectator.decision.is_some() {
        return Err(format!(
            "revision {revision}: spectator received a live decision"
        ));
    }
    for player in &spectator.players {
        if revision == 0 && (!player.hand.is_empty() || !player.known_library_top.is_empty()) {
            return Err(format!(
                "revision 0: spectator saw hidden opening cards for seat {}",
                player.seat.0
            ));
        }
        for card_view in &player.hand {
            if !is_publicly_revealed(card_view.reference)? {
                return Err(format!(
                    "revision {revision}: spectator saw unrevealed hand card for seat {}",
                    player.seat.0
                ));
            }
        }
    }
    let other = match actor {
        SeatId(0) => SeatId(1),
        SeatId(1) => SeatId(0),
        _ => {
            return Err(format!(
                "revision {revision}: unexpected actor seat {}",
                actor.0
            ));
        }
    };
    let opponent = game
        .observe(Viewer::Seat(other))
        .map_err(|error| error.to_string())?;
    if opponent.decision.is_some() {
        return Err(format!(
            "revision {revision}: non-acting seat {} received a live decision",
            other.0
        ));
    }
    let actor_view = opponent
        .player(actor)
        .ok_or_else(|| format!("revision {revision}: missing actor view for opponent"))?;
    if revision == 0 && (!actor_view.hand.is_empty() || !actor_view.known_library_top.is_empty()) {
        return Err(format!(
            "revision 0: seat {} saw hidden opening cards for seat {}",
            other.0, actor.0
        ));
    }
    for card_view in &actor_view.hand {
        let card = state
            .object(card_view.reference)
            .map_err(|error| error.to_string())?;
        if !card.revealed_to.contains(&other)
            && !card.known_to.contains(&other)
            && !is_publicly_revealed(card_view.reference)?
        {
            return Err(format!(
                "revision {revision}: seat {} saw unrevealed hand card for seat {}",
                other.0, actor.0
            ));
        }
    }
    Ok(())
}

fn run(source: &Source, count: usize, report: &mut ReplayReport) -> Result<(), String> {
    if !(2..=source.tape.trace.len()).contains(&count) {
        return Err("replay range must contain both Keeps".to_owned());
    }
    let mut game = source.open()?;
    let opening_snapshot = serde_json::to_value(game.snapshot()).map_err(|error| error.to_string())?;
    let expected_shuffles = later_shuffles(&opening_snapshot)?;
    report.expected_later_shuffles = expected_shuffles.len();
    if count == source.tape.trace.len() && expected_shuffles.len() != EXPECTED_LATER_SHUFFLES {
        return Err(format!(
            "expected {EXPECTED_LATER_SHUFFLES} later search shuffles in proof, found {}",
            expected_shuffles.len()
        ));
    }
    let mut prev_expected_counts = shuffle_counts(&opening_snapshot)?;
    if prev_expected_counts != [0, 0] {
        return Err(format!(
            "expected zero opening search shuffle counts, found {prev_expected_counts:?}"
        ));
    }
    for stock in source.tape.trace.iter().take(count) {
        let result = issue(&game, stock, &source.tape.physical_references);
        let (command, offers_match) =
            result.map_err(|error| format!("revision {}: {error}", stock.revision))?;
        if !offers_match {
            report
                .offer_signature_mismatch_revisions
                .push(stock.revision);
        }
        check_privacy_sentinels(&game, command.pilot, stock.revision)?;
        report.privacy_checks += 1;
        if stock.revision == 0 {
            let before = serde_json::to_vec(&game.snapshot()).unwrap();
            let mut foreign = command.clone();
            foreign.pilot = SeatId(1);
            assert!(game.submit(&foreign).is_err());
            let mut stale = command.clone();
            stale.expected_revision += 1;
            assert!(game.submit(&stale).is_err());
            assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
        }
        let transition = game
            .submit(&command)
            .map_err(|error| format!("revision {}: {error}", stock.revision))?;
        if transition.revision != stock.revision + 1 {
            return Err(format!(
                "revision {}: wrong revision after command",
                stock.revision
            ));
        }
        let next_expected_counts =
            expected_shuffle_counts_at(&expected_shuffles, transition.revision)?;
        if next_expected_counts != prev_expected_counts || transition.revision == count as u64 {
            let snap = serde_json::to_value(game.snapshot()).map_err(|error| error.to_string())?;
            let actual_counts = shuffle_counts(&snap)?;
            if actual_counts != next_expected_counts {
                return Err(format!(
                    "revision {}: shuffle counts {actual_counts:?} differ from expected {next_expected_counts:?}",
                    transition.revision
                ));
            }
            for row in expected_shuffles
                .iter()
                .filter(|row| row.revision > stock.revision && row.revision <= transition.revision)
            {
                report.verified_later_shuffles.push(row.clone());
            }
            prev_expected_counts = next_expected_counts;
        }
        report.accepted.push(command);
        if stock.revision == 0 {
            let saved = serde_json::to_vec(&game.snapshot()).unwrap();
            let decode = || serde_json::from_slice::<Snapshot>(&saved).unwrap();
            assert!(Game::restore(source.catalog.clone(), decode()).is_err());
            let mut omitted: Value = serde_json::from_slice(&saved).unwrap();
            assert!(
                omitted["state"]["rng"]
                    .as_object_mut()
                    .unwrap()
                    .remove("stock_opening")
                    .is_some()
            );
            let omitted = serde_json::from_value::<Snapshot>(omitted).unwrap();
            assert!(Game::restore(source.catalog.clone(), omitted.clone()).is_err());
            assert!(
                Game::restore_with_verified_stock_anchor(source.catalog.clone(), omitted, &game)
                    .is_err()
            );
            let mut missing_version: Value = serde_json::from_slice(&saved).unwrap();
            missing_version.as_object_mut().unwrap().remove("version");
            assert!(serde_json::from_value::<Snapshot>(missing_version).is_err());
            let mut old_version: Value = serde_json::from_slice(&saved).unwrap();
            old_version["version"] = json!(2);
            let old_version = serde_json::from_value::<Snapshot>(old_version).unwrap();
            assert!(
                Game::restore_with_verified_stock_anchor(
                    source.catalog.clone(),
                    old_version,
                    &game
                )
                .is_err()
            );
            let mut empty_proof: Value = serde_json::from_slice(&saved).unwrap();
            empty_proof["state"]["rng"]["stock_opening"]["proof"] = json!({});
            assert!(serde_json::from_value::<Snapshot>(empty_proof).is_err());
            let mut wrong_cursor: Value = serde_json::from_slice(&saved).unwrap();
            wrong_cursor["state"]["players"][0]["shuffle_count"] = json!(1);
            let wrong_cursor = serde_json::from_value::<Snapshot>(wrong_cursor).unwrap();
            assert!(
                Game::restore_with_verified_stock_anchor(
                    source.catalog.clone(),
                    wrong_cursor,
                    &game
                )
                .is_err()
            );
            let mut corrupt: Value = serde_json::from_slice(&saved).unwrap();
            let seed = corrupt["state"]["rng"]["seed"].as_u64().unwrap();
            corrupt["state"]["rng"]["seed"] = json!(seed + 1);
            let corrupt = serde_json::from_value::<Snapshot>(corrupt).unwrap();
            assert!(
                Game::restore_with_verified_stock_anchor(source.catalog.clone(), corrupt, &game)
                    .is_err()
            );
            game = restore_verified_stock_opening_snapshot(
                &source.directory,
                source.catalog.clone(),
                &source.opening,
                decode(),
            )
            .map_err(|error| error.to_string())?;
            assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), saved);
        }
    }
    report.terminal = game.trusted_state().result();
    if count == source.tape.trace.len() {
        if report.terminal != Some(GameResult::Winner(SeatId(1)))
            || scheduler::turn(game.trusted_state()).number != EXPECTED_FINAL_TURN
        {
            return Err("terminal winner or turn differs from the stock record".to_owned());
        }
        if report.verified_later_shuffles != expected_shuffles {
            return Err(format!(
                "verified {} of {} later search shuffles",
                report.verified_later_shuffles.len(),
                expected_shuffles.len()
            ));
        }
    }
    Ok(())
}

fn issue(
    game: &Game,
    stock: &StockDecision,
    registered: &BTreeMap<String, Physical>,
) -> Result<(Command, bool), String> {
    let actor = seat(&stock.actor)?;
    let view = game
        .observe(Viewer::Seat(actor))
        .map_err(|error| error.to_string())?;
    let decision = view
        .decision
        .ok_or_else(|| format!("no live offer to {}", stock.actor))?;
    if view.turn.number != stock.turn
        || view.turn.step != step(stock)?
        || decision.revision != stock.revision
        || decision.actor != actor
        || (decision.kind == DecisionKind::Priority) != (stock.kind == "priority")
    {
        return Err(format!(
            "decision boundary differs at turn {} {:?}",
            view.turn.number, view.turn.step
        ));
    }
    if stock.kind == "mulligan.declare"
        && scheduler::opening_decision_scope(game.trusted_state(), actor)
            .map_err(|error| error.to_string())?
            .is_none()
    {
        return Err("no live opening declaration".to_owned());
    }
    let mut candidates = decision
        .offers
        .iter()
        .filter(|offer| matches_offer(game, registered, offer, &stock.selected));
    let offer = candidates
        .next()
        .ok_or_else(|| format!("stock {} is absent from live grants", stock.selected.action))?;
    if candidates.next().is_some() {
        return Err(format!(
            "stock {} has ambiguous live grants",
            stock.selected.action
        ));
    }
    let selection = selection(game, registered, offer, stock)?;
    let matched = alternative_actions_match(game, registered, &decision, stock);
    Ok((
        Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection,
        },
        matched,
    ))
}

fn alternative_actions_match(
    game: &Game,
    registered: &BTreeMap<String, Physical>,
    decision: &Decision,
    stock: &StockDecision,
) -> bool {
    decision.offers.len() == stock.legal_offers.len()
        && stock.legal_offers.iter().all(|stock| {
            let matches = decision
                .offers
                .iter()
                .filter(|offer| matches_offer(game, registered, offer, stock));
            matches.count() == 1
        })
}

fn matches_offer(
    game: &Game,
    registered: &BTreeMap<String, Physical>,
    offer: &Offer,
    stock: &StockOffer,
) -> bool {
    let (action, source, ability) = match &offer.action {
        Action::Keep => ("keep", None, None),
        Action::Mulligan => ("mulligan", None, None),
        Action::Pass => ("pass", None, None),
        Action::Concede => ("concede", None, None),
        Action::Cast { source, .. } => ("cast", Some(*source), None),
        Action::PlayLand { source } => ("play_land", Some(*source), None),
        Action::Activate { source, ability } => ("activate", Some(*source), Some(ability.as_str())),
        Action::UndoMana { source } => ("undo_mana", Some(*source), None),
        Action::UnlockRoom { .. } | Action::TurnFaceUp { .. } => return false,
        Action::DeclareAttackers => ("attack", None, None),
        Action::DeclareBlockers => ("block", None, None),
        Action::AssignCombatDamage => ("damage", None, None),
        Action::ExileForLater { .. } | Action::TurnFaceUp { .. } => return false,
        Action::Choose | Action::CommanderZone { .. } | Action::ChooseTriggerTargets { .. } => {
            ("choose", None, None)
        }
    };
    if action != stock.action
        || stock.ability.as_deref().is_some_and(|stock_id| {
            !ability.is_some_and(|id| id == stock_id || id.rsplit(':').next() == Some(stock_id))
        })
    {
        return false;
    }
    match (source, stock.source.as_deref().or(stock.card.as_deref())) {
        (None, None) => true,
        (Some(reference), Some(stock_ref)) => {
            same_physical(game, registered, reference, stock_ref)
                && stock.source_zone.as_ref().is_none_or(|zone| {
                    game.trusted_state()
                        .object(reference)
                        .is_ok_and(|card| json!(card.zone) == *zone)
                })
        }
        _ => false,
    }
}

fn selection(
    game: &Game,
    registered: &BTreeMap<String, Physical>,
    offer: &Offer,
    stock: &StockDecision,
) -> Result<Selection, String> {
    let mut inputs = Vec::new();
    for (key, value) in &stock.choices {
        match key.as_str() {
            "cost_option" if value == "normal" => {
                if let Some(slot) = offer.choices.iter().find(|slot| slot.id == "price_option") {
                    push(&mut inputs, slot, vec![option("normal")])?;
                }
            }
            "targets" => {
                for (key, values) in strings_by_slot(value)? {
                    let slot = slot(offer, key).or_else(|_| {
                        let suffix = key
                            .strip_prefix("target_")
                            .ok_or_else(|| format!("unknown target group {key}"))?;
                        slot(offer, &format!("target_group_{suffix}"))
                    })?;
                    let values = values
                        .iter()
                        .map(|value| offered_target(game, registered, slot, value))
                        .collect::<Result<Vec<_>, _>>()?;
                    push(&mut inputs, slot, values)?;
                }
            }
            "choice" if stock.kind == "semantic.choice" => {
                push(
                    &mut inputs,
                    slot(offer, "optional_effect")?,
                    vec![option(string(value)?)],
                )?;
            }
            "search_cards" => {
                let slot = slot(offer, key)?;
                let values = strings(value)?
                    .iter()
                    .map(|value| offered_target(game, registered, slot, value))
                    .collect::<Result<Vec<_>, _>>()?;
                push(&mut inputs, slot, values)?;
            }
            "attackers" | "blocks" => {
                for (source, target) in value
                    .as_object()
                    .ok_or_else(|| "invalid combat assignment".to_owned())?
                {
                    let reference = live_physical(game, registered, source)?;
                    let slot = slot(offer, &combat::declaration_slot_id(reference))?;
                    push(
                        &mut inputs,
                        slot,
                        vec![offered_target(game, registered, slot, string(target)?)?],
                    )?;
                }
            }
            key => {
                return Err(format!(
                    "no verified adapter for {} choice field {key}",
                    stock.kind
                ));
            }
        }
    }
    for slot in &offer.choices {
        let count = inputs
            .iter()
            .find(|entry| entry.slot == slot.id)
            .map_or(0, |entry| entry.values.len());
        if !(usize::from(slot.min)..=usize::from(slot.max)).contains(&count) {
            return Err(format!(
                "recorded move does not supply issued slot {}",
                slot.id
            ));
        }
    }
    Ok(Selection { choices: inputs })
}

fn slot<'a>(offer: &'a Offer, id: &str) -> Result<&'a ChoiceSlot, String> {
    offer
        .choices
        .iter()
        .find(|slot| slot.id == id)
        .ok_or_else(|| format!("live choice slot {id} is absent"))
}

fn push(
    inputs: &mut Vec<ChoiceInput>,
    slot: &ChoiceSlot,
    values: Vec<ChoiceValue>,
) -> Result<(), String> {
    if values.iter().any(|value| !slot.accepts(value))
        || inputs.iter().any(|entry| entry.slot == slot.id)
    {
        return Err(format!("recorded values differ from live slot {}", slot.id));
    }
    inputs.push(ChoiceInput {
        slot: slot.id.clone(),
        values,
    });
    Ok(())
}

fn option(id: &str) -> ChoiceValue {
    ChoiceValue::Option { id: id.to_owned() }
}

fn offered_target(
    game: &Game,
    registered: &BTreeMap<String, Physical>,
    slot: &ChoiceSlot,
    value: &str,
) -> Result<ChoiceValue, String> {
    let mut matches = slot.options.iter().filter(|option| match option {
        ChoiceValue::Target {
            target: Target::Object { object },
        }
        | ChoiceValue::CostObject { object } => same_physical(game, registered, *object, value),
        ChoiceValue::Target {
            target: Target::Player { seat: offered },
        } => seat(value).ok().as_ref() == Some(offered),
        _ => false,
    });
    let selected = matches
        .next()
        .ok_or_else(|| format!("recorded target is absent from live slot {}", slot.id))?;
    if matches.next().is_some() {
        return Err(format!("ambiguous recorded target in slot {}", slot.id));
    }
    Ok(selected.clone())
}

fn same_physical(
    game: &Game,
    registered: &BTreeMap<String, Physical>,
    current: ObjectRef,
    stock_ref: &str,
) -> bool {
    let state = game.trusted_state();
    registered.get(stock_ref).is_some_and(|physical| {
        state.registered_copy(current) == Ok(Some(physical.copy))
            && state
                .object(current)
                .is_ok_and(|card| card.owner == physical.seat)
    })
}

fn live_physical(
    game: &Game,
    registered: &BTreeMap<String, Physical>,
    stock_ref: &str,
) -> Result<ObjectRef, String> {
    game.trusted_state()
        .battlefield()
        .map(|card| card.reference())
        .find(|reference| same_physical(game, registered, *reference, stock_ref))
        .ok_or_else(|| "recorded combat source is not on the current battlefield".to_owned())
}

fn string(value: &Value) -> Result<&str, String> {
    value
        .as_str()
        .ok_or_else(|| "expected a recorded reference".to_owned())
}

fn strings(value: &Value) -> Result<Vec<&str>, String> {
    value
        .as_array()
        .ok_or_else(|| "expected a recorded reference list".to_owned())?
        .iter()
        .map(string)
        .collect()
}

fn strings_by_slot(value: &Value) -> Result<Vec<(&str, Vec<&str>)>, String> {
    value
        .as_object()
        .ok_or_else(|| "expected recorded target groups".to_owned())?
        .iter()
        .map(|(key, value)| Ok((key.as_str(), strings(value)?)))
        .collect()
}

fn seat(actor: &str) -> Result<SeatId, String> {
    match actor {
        "A" => Ok(SeatId(0)),
        "B" => Ok(SeatId(1)),
        _ => Err("stock action names an unregistered seat".to_owned()),
    }
}

fn step(stock: &StockDecision) -> Result<Step, String> {
    Ok(match (stock.phase.as_str(), stock.step.as_str()) {
        ("setup", "mulligan") => Step::Opening,
        ("precombat_main", "main") => Step::PrecombatMain,
        ("postcombat_main", "main") => Step::PostcombatMain,
        ("beginning", "upkeep") => Step::Upkeep,
        ("beginning", "draw") => Step::Draw,
        ("combat", "beginning_combat") => Step::BeginningCombat,
        ("combat", "declare_attackers") => Step::DeclareAttackers,
        ("combat", "declare_blockers") => Step::DeclareBlockers,
        ("combat", "end_combat") => Step::EndCombat,
        ("ending", "end_step") => Step::End,
        _ => return Err("stock decision step has no verified mapping".to_owned()),
    })
}

fn hex_digest(bytes: &[u8]) -> String {
    digest(&SHA256, bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

#[test]
fn mulligan_bottom_on_keep_v1_marker_and_opening_config_contract() {
    use _np_rules_native::game::{
        rules_profile::ConfigMarker,
        scheduler::{MulliganStatus, OpeningDecisionKind},
        state::GameConfig,
    };

    assert_eq!(
        ConfigMarker::MulliganBottomOnKeepVersion.wire_name(),
        "mulligan_bottom_on_keep_version"
    );
    assert_eq!(
        ConfigMarker::MulliganBottomOnKeepVersion.supported_value(),
        Some(1)
    );
    assert_eq!(
        ConfigMarker::MulliganBottomOnKeepVersion
            .stock_wire_probe()
            .accepted_small_integers,
        &[1]
    );

    let default_cfg = GameConfig::default();
    assert_eq!(default_cfg.effective_free_mulligans(2), 0);
    assert_eq!(default_cfg.effective_free_mulligans(3), 1);
    assert_eq!(default_cfg.effective_free_mulligans(4), 1);
    assert!(!default_cfg.effective_first_player_draws(2));
    assert!(default_cfg.effective_first_player_draws(4));

    let explicit_cfg = GameConfig {
        free_mulligans: Some(0),
        first_player_draws_on_turn_one: Some(true),
        ..GameConfig::default()
    };
    assert_eq!(explicit_cfg.effective_free_mulligans(4), 0);
    assert!(explicit_cfg.effective_first_player_draws(2));

    assert_eq!(Step::Opening.phase_index(), 0);
    assert_eq!(Step::Opening.successor(), Some(Step::Untap));
    assert_eq!(
        serde_json::to_value(MulliganStatus::Bottoming).unwrap(),
        json!("bottoming")
    );
    assert_eq!(
        serde_json::to_value(OpeningDecisionKind::Bottom).unwrap(),
        json!("bottom")
    );

    // VerifiedStockOpeningInputs fails closed on wrong hash, schema, or journal digests.
    let valid_hex = "a".repeat(64);
    let bad_schema = serde_json::to_vec(&json!({
        "schema": 2,
        "source_commit": "b".repeat(40),
        "source_tree": "c".repeat(40),
        "capture_sha256": valid_hex,
        "game_id": "stock-opening-001",
        "initial_state_hash": valid_hex,
        "initial_checkpoint": "{}",
        "final_state_hash": valid_hex,
        "semantics_fingerprint": valid_hex,
        "record_sha256": {
            "initial-checkpoint.json.gz": valid_hex,
            "manifest.json": valid_hex,
            "commands.jsonl": valid_hex,
            "events.jsonl": valid_hex,
        },
        "seats": [
            {"key": "A", "label": "A", "entries": [], "objects": []},
            {"key": "B", "label": "B", "entries": [], "objects": []}
        ],
        "chance": {}
    }))
    .unwrap();
    assert!(VerifiedStockOpeningInputs::verify(&bad_schema, &hex_digest(&bad_schema)).is_err());
    assert!(VerifiedStockOpeningInputs::verify(&bad_schema, &"0".repeat(64)).is_err());
    let corrupt = b"{not valid json";
    assert!(VerifiedStockOpeningInputs::verify(corrupt, &hex_digest(corrupt)).is_err());
}

#[test]
fn initial_hand_privacy_across_seats_and_spectator() {
    use null_priority_game_api::{
        NativePriorityGame, NativePriorityRules, PriorityControl, PriorityDecisions, PriorityIssue,
        PriorityReadCursor, PriorityWindowRead, ResidentBrowserView, VerifiedCheckpoint,
    };

    const GAME: &str = "opening-privacy-001";
    const FINGERPRINT: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    struct NoAdvanceRules;
    impl NativePriorityRules for NoAdvanceRules {
        fn semantics_fingerprint(&self) -> &str {
            FINGERPRINT
        }
        fn read_window(
            &mut self,
            _checkpoint: &VerifiedCheckpoint,
            _submitted: &null_priority_game_api::PreparedPriorityPass,
            _cursor: PriorityReadCursor<'_>,
        ) -> std::io::Result<PriorityWindowRead> {
            Err(std::io::Error::new(
                std::io::ErrorKind::Unsupported,
                "unexpected handoff in privacy test",
            ))
        }
    }

    let temp = tempfile::tempdir().unwrap();
    let dir = temp.path().join(GAME);
    fs::create_dir(&dir).unwrap();
    let mut decisions = PriorityDecisions::new(0);
    decisions
        .issue(PriorityIssue {
            actor: "A",
            revision: 0,
            allowed_actions: vec!["pass".into()],
            payload: serde_json::value::to_raw_value(&json!({
                "stack": [],
                "legal": {"actions": [{"id": "pass", "action": "pass"}]},
                "yield_modes": ["none"]
            }))
            .unwrap(),
            control: PriorityControl {
                actor_in_game: true,
                controller: None,
            },
        })
        .unwrap();
    let state = json!({
        "game_id": GAME, "revision": 0, "event_sequence": 0, "turn_sequence": 1,
        "active_player": "A", "phase": "precombat_main", "step": "main", "phase_index": 3,
        "priority_epoch": 1, "priority_player": "A", "priority_passes": [],
        "turn_order": ["A", "B", "C", "D"],
        "players": {
            "A": {"in_game": true}, "B": {"in_game": true},
            "C": {"in_game": true}, "D": {"in_game": false}
        },
        "cards": {}, "stack": [], "combat": {}, "events": [], "capabilities": {},
        "pending_decision": decisions.pending(), "ref_counters": {"decision": decisions.counter()},
        "opportunity_sequence": 0, "action_opportunities": [],
    });
    let hash = hex_digest(&serde_json::to_vec(&state).unwrap());
    fs::write(
        dir.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "game_id": GAME, "final_state_hash": hash,
            "status": "created", "semantics_fingerprint": FINGERPRINT
        }))
        .unwrap(),
    )
    .unwrap();
    fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "kind": "authoritative-checkpoint",
            "state_hash": hash, "state": state
        }))
        .unwrap(),
    )
    .unwrap();

    let game = NativePriorityGame::open(temp.path(), GAME, NoAdvanceRules).unwrap();
    assert!(game.priority_grant("pilot:A").is_some());
    for principal in ["pilot:B", "pilot:C", "pilot:D", "spectator"] {
        assert!(game.priority_grant(principal).is_none());
    }

    let mut view = ResidentBrowserView::default();
    let view_a = view.observe(&game, Some("A"), "seat-a", true).unwrap();
    assert!(view_a["packet"]["state"]["players"]["A"].get("hand").is_some());
    for other in ["B", "C", "D"] {
        assert!(view_a["packet"]["state"]["players"][other].get("hand").is_none());
    }
    assert_eq!(view_a["packet"]["decision"]["actor"], "A");
    assert_eq!(view_a["lifecycle"]["pending_principals"], json!(["pilot:A"]));

    let view_b = view.observe(&game, Some("B"), "seat-b", true).unwrap();
    assert!(view_b["packet"]["state"]["players"]["B"].get("hand").is_some());
    for other in ["A", "C", "D"] {
        assert!(view_b["packet"]["state"]["players"][other].get("hand").is_none());
    }
    assert_eq!(view_b["packet"]["decision"], Value::Null);

    let view_spec = view.observe(&game, None, "spectator", true).unwrap();
    assert_eq!(view_spec["packet"]["principal"], "spectator");
    assert_eq!(view_spec["packet"]["decision"], Value::Null);
    for seat in ["A", "B", "C", "D"] {
        assert!(view_spec["packet"]["state"]["players"][seat].get("hand").is_none());
    }

    let view_elim = view.observe(&game, Some("D"), "seat-d", true).unwrap();
    assert_eq!(view_elim["packet"]["decision"], Value::Null);
    for seat in ["A", "B", "C", "D"] {
        assert!(view_elim["packet"]["state"]["players"][seat].get("hand").is_none());
    }
}

#[test]
fn replay_harness_rejects_corrupted_bundle_wrong_tape_hash_and_wrong_pack_hash() {
    for pinned in [PINNED_OPENING_INPUT_SHA256, PINNED_ACTION_TAPE_SHA256] {
        assert_eq!(pinned.len(), 64);
        assert!(
            pinned
                .bytes()
                .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
        );
    }

    // Corrupted opening bundle (trailing byte, malformed JSON, wrong hash, bad schema).
    let raw_bundle = serde_json::to_vec(&json!({
        "schema": 1,
        "source_commit": "b".repeat(40),
        "source_tree": "c".repeat(40),
        "capture_sha256": "a".repeat(64),
        "game_id": "stock-opening-001",
        "initial_state_hash": "a".repeat(64),
        "initial_checkpoint": "{}",
        "final_state_hash": "a".repeat(64),
        "semantics_fingerprint": "a".repeat(64),
        "record_sha256": {
            "initial-checkpoint.json.gz": "a".repeat(64),
            "manifest.json": "a".repeat(64),
            "commands.jsonl": "a".repeat(64),
            "events.jsonl": "a".repeat(64),
        },
        "seats": [
            {"key": "A", "label": "A", "entries": [], "objects": []},
            {"key": "B", "label": "B", "entries": [], "objects": []}
        ],
        "chance": {}
    }))
    .unwrap();
    let bundle_digest = hex_digest(&raw_bundle);
    let mut corrupted_bundle = raw_bundle.clone();
    corrupted_bundle.push(b'\n');
    assert!(verify_opening_bundle(&corrupted_bundle, &bundle_digest).is_err());
    assert!(verify_opening_bundle(&raw_bundle, PINNED_OPENING_INPUT_SHA256).is_err());
    let bad_json = b"{truncated";
    assert!(verify_opening_bundle(bad_json, &hex_digest(bad_json)).is_err());

    // Wrong tape hash, wrong schema, wrong opening digest, and wrong trace length.
    let tape_bytes = serde_json::to_vec(&json!({
        "schema": 1,
        "opening_input_sha256": PINNED_OPENING_INPUT_SHA256,
        "physical_references": {},
        "trace": []
    }))
    .unwrap();
    let tape_digest = hex_digest(&tape_bytes);
    assert!(
        verify_action_tape(&tape_bytes, PINNED_ACTION_TAPE_SHA256, PINNED_OPENING_INPUT_SHA256)
            .err()
            .unwrap()
            .contains("action tape sha256 mismatch")
    );
    assert!(
        verify_action_tape(&tape_bytes, &tape_digest, &wrong_digest(PINNED_OPENING_INPUT_SHA256))
            .err()
            .unwrap()
            .contains("opening_input_sha256 mismatch")
    );
    assert!(
        verify_action_tape(&tape_bytes, &tape_digest, PINNED_OPENING_INPUT_SHA256)
            .err()
            .unwrap()
            .contains("169")
    );
    let bad_schema_tape = serde_json::to_vec(&json!({
        "schema": 2,
        "opening_input_sha256": PINNED_OPENING_INPUT_SHA256,
        "physical_references": {},
        "trace": []
    }))
    .unwrap();
    assert!(
        verify_action_tape(
            &bad_schema_tape,
            &hex_digest(&bad_schema_tape),
            PINNED_OPENING_INPUT_SHA256
        )
        .err()
        .unwrap()
        .contains("schema 2")
    );

    // Wrong pack hash and invalid pack JSON.
    let fake_pack = b"{}";
    assert!(
        verify_pack_bytes(fake_pack, PINNED_OPENING_INPUT_SHA256)
            .err()
            .unwrap()
            .contains("pack sha256 mismatch")
    );
    assert!(verify_pack_bytes(fake_pack, &hex_digest(fake_pack)).is_err());

    // Later search shuffle proof extraction and cumulative counts.
    let snap = json!({
        "state": {
            "players": [{"shuffle_count": 1}, {"shuffle_count": 0}],
            "rng": {
                "stock_opening": {
                    "proof": {
                        "searches": [
                            {"seat": 0, "revision": 20, "turn": 3, "occurrence": 1},
                            {"seat": 1, "revision": 55, "turn": 7, "occurrence": 1},
                            {"seat": 0, "revision": 90, "turn": 11, "occurrence": 2},
                            {"seat": 1, "revision": 130, "turn": 15, "occurrence": 2}
                        ]
                    }
                }
            }
        }
    });
    let shuffles = later_shuffles(&snap).unwrap();
    assert_eq!(shuffles.len(), EXPECTED_LATER_SHUFFLES);
    assert_eq!(shuffle_counts(&snap).unwrap(), [1, 0]);
    assert_eq!(expected_shuffle_counts_at(&shuffles, 19).unwrap(), [0, 0]);
    assert_eq!(expected_shuffle_counts_at(&shuffles, 20).unwrap(), [1, 0]);
    assert_eq!(expected_shuffle_counts_at(&shuffles, 55).unwrap(), [1, 1]);
    assert_eq!(expected_shuffle_counts_at(&shuffles, 90).unwrap(), [2, 1]);
    assert_eq!(expected_shuffle_counts_at(&shuffles, 130).unwrap(), [2, 2]);
    assert!(later_shuffles(&json!({"state": {}})).is_err());
    assert!(shuffle_counts(&json!({"state": {"players": []}})).is_err());
}
