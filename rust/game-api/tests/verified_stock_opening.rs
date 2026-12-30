#![cfg(feature = "native-game")]

use std::{collections::BTreeMap, fs, path::PathBuf, sync::Arc};

use _quorune_rules_native::game::{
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

impl Source {
    fn read() -> Self {
        let capsule = PathBuf::from(
            std::env::var_os("NP_STOCK_DUEL_CAPSULE").expect("private capsule directory"),
        );
        let opening_digest = std::env::var("NP_STOCK_DUEL_OPENING_SHA256")
            .expect("independently approved opening hash");
        let tape_digest = std::env::var("NP_STOCK_DUEL_TAPE_SHA256")
            .expect("independently approved action tape hash");
        let bundle = fs::read(capsule.join("opening-inputs.json")).unwrap();
        let opening = VerifiedStockOpeningInputs::verify(&bundle, &opening_digest).unwrap();
        let mut corrupted = bundle.clone();
        corrupted.push(b'\n');
        assert!(VerifiedStockOpeningInputs::verify(&corrupted, &opening_digest).is_err());
        let bundle: Value = serde_json::from_slice(&bundle).unwrap();
        let directory =
            GameRecordDirectory::open(&capsule.join("stock"), bundle["game_id"].as_str().unwrap())
                .unwrap();
        let tape_bytes = fs::read(capsule.join("action-tape.json")).unwrap();
        assert_eq!(hex_digest(&tape_bytes), tape_digest);
        let tape: ReplayTape = serde_json::from_slice(&tape_bytes).unwrap();
        assert_eq!(tape.schema, 1);
        assert_eq!(tape.opening_input_sha256, opening_digest);
        assert_eq!(tape.trace.len(), 169);
        let pack =
            std::env::var_os("NP_STOCK_DUEL_PACK").expect("strictly admitted exact two-deck pack");
        let pack_bytes = fs::read(pack).unwrap();
        assert_eq!(
            hex_digest(&pack_bytes),
            std::env::var("NP_STOCK_DUEL_PACK_SHA256").unwrap()
        );
        let catalog = Arc::new(Catalog::from_json(&pack_bytes).unwrap());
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
        .unwrap_or(169);
    let mut report = ReplayReport::default();
    let outcome = run(&source, expected, &mut report);
    report.first_divergence = outcome.err();
    if let Some(path) = std::env::var_os("NP_STOCK_DUEL_REPLAY_RECEIPT") {
        fs::write(path, serde_json::to_vec_pretty(&report).unwrap()).unwrap();
    }
    println!(
        "accepted {}, offer signature mismatches {}, terminal {:?}",
        report.accepted.len(),
        report.offer_signature_mismatch_revisions.len(),
        report.terminal
    );
    assert!(
        report.first_divergence.is_none(),
        "{:?}",
        report.first_divergence
    );
    assert_eq!(report.accepted.len(), expected);
}

#[test]
#[ignore = "requires the verified stock archive and a strictly loaded incomplete Catalog"]
fn stock_duel_missing_exact_registration_is_denied() {
    let source = Source::read();
    let error = source
        .open()
        .err()
        .expect("a Catalog with missing physical definitions cannot start the original duel");
    assert!(
        error.contains("ordered physical deck has no exact registration"),
        "genuine opening must reach exact registration admission: {error}"
    );
}

#[derive(Default, Serialize)]
struct ReplayReport {
    accepted: Vec<Command>,
    offer_signature_mismatch_revisions: Vec<u64>,
    first_divergence: Option<String>,
    terminal: Option<GameResult>,
}

fn run(source: &Source, count: usize, report: &mut ReplayReport) -> Result<(), String> {
    if !(2..=source.tape.trace.len()).contains(&count) {
        return Err("replay range must contain both Keeps".to_owned());
    }
    let mut game = source.open()?;
    for stock in source.tape.trace.iter().take(count) {
        let result = issue(&game, stock, &source.tape.physical_references);
        let (command, offers_match) =
            result.map_err(|error| format!("revision {}: {error}", stock.revision))?;
        if !offers_match {
            report
                .offer_signature_mismatch_revisions
                .push(stock.revision);
        }
        if stock.revision == 0 {
            let before = serde_json::to_vec(&game.snapshot()).unwrap();
            assert!(game.observe(Viewer::Spectator).unwrap().decision.is_none());
            assert!(
                game.observe(Viewer::Seat(SeatId(1)))
                    .unwrap()
                    .decision
                    .is_none()
            );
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
    if count == source.tape.trace.len()
        && (report.terminal != Some(GameResult::Winner(SeatId(1)))
            || scheduler::turn(game.trusted_state()).number != 18)
    {
        return Err("terminal winner or turn differs from the stock record".to_owned());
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
        Action::DeclareAttackers => ("attack", None, None),
        Action::DeclareBlockers => ("block", None, None),
        Action::AssignCombatDamage => ("damage", None, None),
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
    use _quorune_rules_native::game::{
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
