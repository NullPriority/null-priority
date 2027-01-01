//! Paired, local-only policy trials. Consumers are offline reviewers.
//! Dependencies are np-ai, the native game and serde_json. Run np-sim with
//! a reviewed pack, seed, first seat, limit, seat policies and deck names.
//! Only the acting seat's observation goes to the CPU evaluator. JSONL
//! contains private choices from multiple seats. Never send it to players,
//! include it in a commit or feed it back into a policy.
//! A deterministic replay must match ordered events and the final snapshot.
//! Use `np-sim bench PACK SEED SEED_COUNT MAX_DECISIONS POLICIES D1 D2 D3 D4`
//! to measure native games without tracing, shadow evaluation or replay.
//! No training, network, deployment or authoritative AI decisions here.
#![forbid(unsafe_code)]

mod bench;
mod probe;
mod recorder;
mod review;
mod targets;

use _np_rules_native::game::{
    Catalog,
    artifacts::{CapabilityProfile, DeckDefinition},
    state::{DeckSetup, GameConfig, PlayerSetup, SeatId},
};
use np_ai::policy::{Policy, PolicyVersion};

use serde_json::{Value, json};
use std::{
    env, fs,
    io::{self, Write},
    sync::Arc,
};

#[derive(Clone)]
struct Trial {
    path: String,
    seed: u64,
    first: u16,
    limit: usize,
    pilots: Vec<PolicyVersion>,
    decks: Vec<String>,
}

fn parse(args: Vec<String>) -> Result<Trial, String> {
    let usage = "np-sim PACK SEED FIRST_SEAT MAX_DECISIONS POLICY[,POLICY...] DECK DECK [DECK ...]";
    let [path, seed, first, limit, pilots, decks @ ..] = args.as_slice() else {
        return Err(usage.into());
    };
    if !(2..=6).contains(&decks.len()) {
        return Err(usage.into());
    }
    let mut pilots = pilots
        .split(',')
        .map(|s| PolicyVersion::from_id(s).ok_or_else(|| format!("unknown policy {s}")))
        .collect::<Result<Vec<_>, _>>()?;
    if pilots.len() == 1 {
        pilots.resize(decks.len(), pilots[0]);
    }
    if pilots.len() != decks.len() {
        return Err("provide one policy or one per seat".into());
    }
    let seed = seed.parse().map_err(|_| "invalid seed")?;
    let first = first.parse().map_err(|_| "invalid first seat")?;
    let limit = limit.parse().map_err(|_| "invalid decision budget")?;
    if usize::from(first) >= decks.len() || !(1..=100_000).contains(&limit) {
        return Err(usage.into());
    }
    Ok(Trial {
        path: path.clone(),
        seed,
        first,
        limit,
        pilots,
        decks: decks.to_vec(),
    })
}

fn emit(out: &mut impl Write, row: Value) -> Result<(), String> {
    serde_json::to_writer(&mut *out, &row).map_err(|e| e.to_string())?;
    writeln!(out).map_err(|e| e.to_string())
}

fn load(path: &str) -> Result<Arc<Catalog>, String> {
    let bytes = fs::read(path).map_err(|e| e.to_string())?;
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview)
        .map(Arc::new)
        .map_err(|e| e.to_string())
}

fn registered<'a>(
    catalog: &'a Catalog,
    names: &[String],
) -> Result<Vec<&'a DeckDefinition>, String> {
    names
        .iter()
        .map(|name| {
            let mut matches = catalog.decks().iter().filter(|d| d.name == *name);
            let deck = matches
                .next()
                .ok_or_else(|| format!("unregistered deck {name}"))?;
            if matches.next().is_some() {
                return Err(format!("ambiguous deck {name}"));
            }
            Ok(deck)
        })
        .collect()
}

fn setup(trial: &Trial, roster: &[&DeckDefinition]) -> (DeckSetup, Vec<Policy>) {
    let mut players = Vec::new();
    let mut pilots = Vec::new();
    for (i, deck) in roster.iter().enumerate() {
        players.push(PlayerSetup {
            label: format!("seat-{i}"),
            library: deck
                .main
                .iter()
                .flat_map(|e| std::iter::repeat_n(e.card.clone(), usize::from(e.quantity)))
                .collect(),
            commanders: vec![deck.commander.clone()],
        });
        let policy = Policy::with_version(SeatId(i as u16), trial.seed, trial.pilots[i]);
        pilots.push(policy);
    }
    let setup = DeckSetup {
        game_id: format!("trial-{}-{}", trial.seed, trial.first),
        players,
        seed: trial.seed,
        first_player: SeatId(trial.first),
        config: GameConfig {
            starting_life: 40,
            ..GameConfig::default()
        },
    };
    (setup, pilots)
}

fn dispatch(mut args: Vec<String>, out: &mut impl Write) -> Result<u8, String> {
    if args.first().is_some_and(|s| s == "targets") {
        args.remove(0);
        probe::run_targets(args, out)?;
        Ok(0)
    } else if args.first().is_some_and(|s| s == "probe") {
        args.remove(0);
        probe::run(args, out)?;
        Ok(0)
    } else if args
        .first()
        .is_some_and(|s| matches!(s.as_str(), "profile" | "measure"))
    {
        let instrument = args.remove(0) == "profile";
        bench::single(args, out, instrument)
    } else if args.first().is_some_and(|s| s == "bench") {
        args.remove(0);
        bench::run(args, out)
    } else {
        recorder::run(parse(args)?, out)?;
        Ok(0)
    }
}

fn worker() -> Result<u8, String> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    let result = dispatch(env::args().skip(1).collect(), &mut out);
    out.flush().map_err(|e| e.to_string())?;
    result
}

fn main() -> std::process::ExitCode {
    // Deep V6 resolution can exhaust the small Windows executable stack.
    // Reserve a single bounded worker for the entire invocation, outside
    // any timed sections. Keep the output stream private to this worker.
    let result = std::thread::Builder::new()
        .name("np-sim".into())
        .stack_size(32 * 1024 * 1024)
        .spawn(worker)
        .map_err(|e| format!("could not start simulator: {e}"))
        .and_then(|thread| thread.join().map_err(|_| "simulator panicked".to_owned()))
        .and_then(|result| result);
    match result {
        Ok(code) => std::process::ExitCode::from(code),
        Err(error) => {
            let mut out = io::stdout().lock();
            let _ = emit(&mut out, json!({"type":"fault","error":error}));
            let _ = out.flush();
            eprintln!("{error}");
            std::process::ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn trial(s: &str) -> Result<Trial, String> {
        parse(s.split_whitespace().map(String::from).collect())
    }
    #[test]
    #[ignore = "requires the reviewed V2 roster pack"]
    fn opening_decisions_use_the_configured_draw_and_redraw_rules() {
        use _np_rules_native::game::{Game, Viewer, wire::Action};
        let path = env::var("NP_SIM_ROSTER_PACK").unwrap();
        let catalog = load(&path).unwrap();
        let decision =
            |seats: usize, seed: u64, first: u8, free: Option<u32>, draws: Option<bool>| {
                let trial = Trial {
                    path: path.clone(),
                    seed,
                    first: first.into(),
                    limit: 100,
                    decks: ["Armory", "Sky patrol", "Armory", "Sky patrol"][..seats]
                        .iter()
                        .map(|s| s.to_string())
                        .collect(),
                    pilots: vec![PolicyVersion::V15; seats],
                };
                let roster = registered(&catalog, &trial.decks).unwrap();
                let (mut input, mut pilots) = setup(&trial, &roster);
                input.config.free_mulligans = free;
                input.config.first_player_draws_on_turn_one = draws;
                let mut game = Game::create(catalog.clone(), input).unwrap();
                let actor = SeatId(1);
                if first == 0 {
                    game.submit_pilot(SeatId(0), &mut pilots[0])
                        .unwrap()
                        .unwrap();
                }
                assert_eq!(game.decision_owner(), Some(actor));
                let view = game.observe(Viewer::Seat(actor)).unwrap();
                let cards = view
                    .player(actor)
                    .unwrap()
                    .hand
                    .iter()
                    .map(|c| c.name.clone().unwrap())
                    .collect::<Vec<_>>();
                let (cmd, _, issued) = game
                    .submit_pilot_recorded(actor, &mut pilots[1])
                    .unwrap()
                    .unwrap();
                let action = issued
                    .offers
                    .into_iter()
                    .find(|o| o.id == cmd.offer_id)
                    .unwrap()
                    .action;
                (cards, action)
            };
        let (slow, duel) = decision(2, 136, 0, None, None);
        assert_eq!(duel, Action::Keep);
        assert_eq!(slow.iter().filter(|n| n.as_str() == "Island").count(), 2);
        assert_eq!(
            decision(4, 136, 0, None, None),
            (slow.clone(), Action::Mulligan)
        );
        assert_eq!(
            decision(4, 136, 0, Some(0), None),
            (slow.clone(), Action::Keep)
        );
        assert_eq!(decision(2, 136, 0, Some(1), None), (slow, Action::Keep));
        // A cheap creature makes a turn-one play possible on one Island.
        // This deal has no accelerant and isolates the first draw rule.
        let (one, on_draw) = decision(2, 21, 0, None, None);
        assert_eq!(on_draw, Action::Keep);
        assert!(one.iter().any(|n| n == "Flying Men"));
        assert_eq!(one.iter().filter(|n| n.as_str() == "Island").count(), 1);
        assert_eq!(
            decision(2, 21, 1, None, None),
            (one.clone(), Action::Mulligan)
        );
        assert_eq!(decision(2, 21, 1, None, Some(true)), (one, Action::Keep));

        // A different seven also contains Sol Ring. In V6 a functional
        // hand requires an explicit override before spending a card.
        // A pilot must not fabricate that override.
        let (accelerated, draw) = decision(2, 157, 0, None, None);
        assert!(accelerated.iter().any(|n| n == "Sol Ring"));
        assert_eq!(draw, Action::Keep);
        let expected = if catalog.schema_version() >= 6 {
            Action::Keep
        } else {
            Action::Mulligan
        };
        assert_eq!(
            decision(2, 157, 1, None, None),
            (accelerated.clone(), expected)
        );
        assert_eq!(
            decision(2, 157, 1, None, Some(true)),
            (accelerated, Action::Keep)
        );
    }
    #[test]
    #[ignore = "requires the reviewed eight-deck fixture"]
    fn opening_colors_spend_only_a_free_multiplayer_redraw() {
        use _np_rules_native::game::{Game, Viewer, wire::Action};
        let path = env::var("NP_SIM_ROSTER_PACK").unwrap();
        let catalog = load(&path).unwrap();
        for (version, free, expected) in [
            (PolicyVersion::V20, None, Action::Keep),
            (PolicyVersion::V21, None, Action::Mulligan),
            (PolicyVersion::V21, Some(0), Action::Keep),
        ] {
            let trial = Trial {
                path: path.clone(),
                seed: 450007,
                first: 2,
                limit: 12000,
                decks: ["Spring tide", "Marsh giants", "Wing guard", "Red cliffs"]
                    .map(String::from)
                    .to_vec(),
                pilots: vec![version; 4],
            };
            let roster = registered(&catalog, &trial.decks).unwrap();
            let (mut input, mut pilots) = setup(&trial, &roster);
            input.config.free_mulligans = free;
            let mut game = Game::create(catalog.clone(), input).unwrap();
            let actor = SeatId(2);
            assert_eq!(game.decision_owner(), Some(actor));
            let view = game.observe(Viewer::Seat(actor)).unwrap();
            let hand = &view.player(actor).unwrap().hand;
            assert_eq!(
                hand.iter()
                    .filter(|c| c.name.as_deref() == Some("Island"))
                    .count(),
                2
            );
            assert!(
                hand.iter()
                    .any(|c| c.name.as_deref() == Some("Alabaster Host Sanctifier"))
            );
            let (cmd, _, d) = game
                .submit_pilot_recorded(actor, &mut pilots[2])
                .unwrap()
                .unwrap();
            let accepted = d.offers.iter().find(|o| o.id == cmd.offer_id).unwrap();
            assert_eq!(accepted.action, expected);
        }
    }

    #[test]
    fn bounds_and_invalid_rosters_fail_closed() {
        for s in [
            "p 1 2 500 bounded-combat-v7 a b",
            "p 1 0 0 bounded-combat-v7 a b",
            "p 1 0 1 invalid a b",
            "p 1 0 100 bounded-combat-v7,bounded-combat-v7 a b c",
        ] {
            assert!(trial(s).is_err());
        }
    }
    #[test]
    fn pod_with_mixed_policies() {
        let t=trial("p 2 3 100 bounded-combat-v7,bounded-combinations-v6,bounded-combinations-v6,bounded-combinations-v6 a b c d").unwrap();
        assert_eq!(t.pilots[0], PolicyVersion::V7);
        assert_eq!(t.pilots[3], PolicyVersion::V6);
    }
}
