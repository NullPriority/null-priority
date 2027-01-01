//! Native wall-clock benchmark. One seed has sixteen trials covering every
//! (deck, seat, first seat) cell once. Policies stay with their decks.
//! Rotations share a seed and seating order, so they are correlated.
//! Only terminal trials enter the timing distribution and victory totals.

use super::{Catalog, DeckSetup, Policy, Trial, emit, load, parse, registered, setup};
use _np_rules_native::game::Game;
use _np_rules_native::game::state::GameResult;
use serde_json::{Value, json};
use std::{
    io::Write,
    sync::Arc,
    time::{Duration, Instant},
};

const SEATS: usize = 4;
const CELLS: usize = SEATS * SEATS;

fn plan(mut args: Vec<String>) -> Result<(Trial, usize), String> {
    if args.len() != 5 + SEATS {
        return Err(
            "np-sim bench PACK START_SEED SEED_COUNT MAX_DECISIONS POLICY[,POLICY...] D1 D2 D3 D4"
                .into(),
        );
    }
    let count = args[2].parse::<usize>().map_err(|_| "invalid seed count")?;
    args[2] = "0".into();
    let trial = parse(args)?;
    if !(1..=10_000).contains(&count) || trial.seed.checked_add((count - 1) as u64).is_none() {
        return Err("expected 1..=10000 consecutive u64 seeds".into());
    }
    Ok((trial, count))
}

fn schedule(original: &Trial, index: usize) -> (Trial, [usize; SEATS]) {
    let rotation = (index % CELLS) / SEATS;
    let mut trial = original.clone();
    trial.seed += (index / CELLS) as u64;
    trial.first = (index % SEATS) as u16;
    trial.decks.rotate_left(rotation);
    trial.pilots.rotate_left(rotation);
    (trial, std::array::from_fn(|seat| (seat + rotation) % SEATS))
}

#[derive(Default)]
struct Attempt {
    creation: Duration,
    execution: Duration,
    decisions: usize,
    turns: u64,
    outcome: Option<GameResult>,
    error: Option<String>,
}

impl Attempt {
    fn stop(&self) -> &'static str {
        if self.error.is_some() {
            "fault"
        } else if self.outcome.is_some() {
            "terminal"
        } else {
            "budget"
        }
    }

    fn wall(&self) -> Duration {
        self.creation + self.execution
    }
}

// Keep timing free of JSON serialization, policy construction, action
// advice from external scorers, shadow evaluation, observation and replay.
// Game::submit_pilot still has to derive its own legal native observation.
fn measure(
    catalog: Arc<Catalog>,
    setup: DeckSetup,
    pilots: &mut [Policy],
    budget: usize,
) -> Attempt {
    let mut row = Attempt::default();
    let begin = Instant::now();
    let created = Game::create(catalog, setup);
    row.creation = begin.elapsed();
    let mut game = match created {
        Ok(game) => game,
        Err(err) => {
            row.error = Some(format!("create failed: {err}"));
            return row;
        }
    };
    let begin = Instant::now();
    while !game.is_over() && row.decisions < budget {
        let Some(actor) = game.decision_owner() else {
            row.error = Some("no decision owner".into());
            break;
        };
        let Some(pilot) = pilots.get_mut(usize::from(actor.0)) else {
            row.error = Some("actor outside roster".into());
            break;
        };
        match game.submit_pilot(actor, pilot) {
            Ok(Some(_)) => row.decisions += 1,
            Ok(None) => {
                row.error = Some(format!("seat {} skipped a live decision", actor.0));
                break;
            }
            Err(e) => {
                row.error = Some(format!("seat {} failed: {e}", actor.0));
                break;
            }
        }
    }
    row.execution = begin.elapsed();
    row.turns = game.trusted_state().turn_sequence();
    row.outcome = game.trusted_state().result();
    if row.error.is_none()
        && (row.outcome.is_some() != game.is_over()
            || matches!(row.outcome,Some(GameResult::Winner(seat)) if usize::from(seat.0)>=SEATS))
    {
        row.error = Some("inconsistent result".into());
    }
    row
}

fn ms(t: Duration) -> f64 {
    t.as_secs_f64() * 1_000.
}

fn rate(n: usize, t: Duration) -> Option<f64> {
    (!t.is_zero()).then(|| n as f64 / t.as_secs_f64())
}

fn distribution(values: impl Iterator<Item = f64>) -> Value {
    let mut samples: Vec<_> = values.collect();
    if samples.is_empty() {
        return Value::Null;
    }
    samples.sort_by(f64::total_cmp);
    let n = samples.len();
    let median = (samples[(n - 1) / 2] + samples[n / 2]) / 2.;
    json!({"n":n,"min":samples[0],"median":median,
        "p95":samples[(95*n).div_ceil(100)-1],"max":samples[n-1]})
}

#[derive(Default)]
struct Summary {
    terminal: Vec<Attempt>,
    budget: usize,
    faults: usize,
    draws: usize,
    wins: [usize; SEATS],
    total_decisions: usize,
    all_wall: Duration,
}

impl Summary {
    fn add(&mut self, row: Attempt, slots: [usize; SEATS]) {
        self.total_decisions += row.decisions;
        self.all_wall += row.wall();
        if row.error.is_some() {
            self.faults += 1;
        } else if let Some(outcome) = row.outcome {
            match outcome {
                GameResult::Winner(seat) => self.wins[slots[usize::from(seat.0)]] += 1,
                GameResult::Draw => self.draws += 1,
            }
            self.terminal.push(row);
        } else {
            self.budget += 1;
        }
    }

    fn status(&self) -> u8 {
        if self.faults > 0 {
            1
        } else if self.budget > 0 {
            2
        } else {
            0
        }
    }

    fn report(&self) -> Value {
        let rows = &self.terminal;
        let total: Duration = rows.iter().map(Attempt::wall).sum();
        let execution: Duration = rows.iter().map(|r| r.execution).sum();
        let decisions: usize = rows.iter().map(|r| r.decisions).sum();
        json!({"type":"benchmark_summary","format":1,
            "attempts":rows.len()+self.budget+self.faults,"terminal":rows.len(),
            "budget":self.budget,"faults":self.faults,"complete":self.status()==0,
            "all_decisions":self.total_decisions,"all_game_ms":ms(self.all_wall),
            "draws":self.draws,"wins_by_input_slot":self.wins,
            "terminal_only":{
                "creation_ms":distribution(rows.iter().map(|r|ms(r.creation))),
                "execution_ms":distribution(rows.iter().map(|r|ms(r.execution))),
                "game_ms":distribution(rows.iter().map(|r|ms(r.wall()))),
                "turns":distribution(rows.iter().map(|r|r.turns as f64)),
                "decisions":distribution(rows.iter().map(|r|r.decisions as f64)),
                "decisions_per_second":rate(decisions,execution),
                "games_per_second":rate(rows.len(),total)
            }
        })
    }
}

pub(super) fn run(args: Vec<String>, out: &mut impl Write) -> Result<u8, String> {
    let (original, count) = plan(args)?;
    let start = Instant::now();
    let catalog = load(&original.path)?;
    let load_ms = ms(start.elapsed());
    let roster = registered(&catalog, &original.decks)?;
    emit(
        out,
        json!({"type":"benchmark","format":1, "schedule":"cyclic_seats_cross_first_v1",
        "catalog":catalog.fingerprint(),"schema":catalog.schema_version(),
        "provenance":catalog.provenance(),"profile":"commander_review",
        "sim_version":env!("CARGO_PKG_VERSION"),"debug_assertions":cfg!(debug_assertions),
        "manifest":roster,"policies":original.pilots,"decks":original.decks,
        "start_seed":original.seed,"seed_count":count,"games":count*CELLS,
        "budget":original.limit,"starting_life":40,"load_ms":load_ms,
        "replay_verified":false,"scoring_trace":false}),
    )?;
    let mut summary = Summary::default();
    for index in 0..count * CELLS {
        let (trial, slots) = schedule(&original, index);
        let decks = slots.map(|i| roster[i]);
        let (settings, mut pilots) = setup(&trial, &decks);
        let row = measure(catalog.clone(), settings, &mut pilots, trial.limit);
        emit(
            out,
            json!({"type":"benchmark_game","index":index,"seed":trial.seed,
                "first":trial.first,"input_slots":slots,"decks":trial.decks,"policies":trial.pilots,
                "budget":trial.limit,"turns":row.turns,"decisions":row.decisions,
                "creation_ms":ms(row.creation),"execution_ms":ms(row.execution),
                "game_ms":ms(row.wall()),"decisions_per_second":rate(row.decisions,row.execution),
                "stop":row.stop(),"outcome":row.outcome,"error":row.error
            }),
        )?;
        summary.add(row, slots);
    }
    emit(out, summary.report())?;
    Ok(summary.status())
}

/// Re-run a single problematic rotation using the exact seated inputs
/// from a benchmark_game row. The profile build reports instrumented time
/// separately so that it cannot silently enter the release benchmark.
pub(super) fn single(
    args: Vec<String>,
    out: &mut impl Write,
    instrument: bool,
) -> Result<u8, String> {
    let trial = parse(args)?;
    if trial.decks.len() != SEATS {
        return Err("measure and profile require four seated decks".into());
    }
    let catalog = load(&trial.path)?;
    let roster = registered(&catalog, &trial.decks)?;
    let (settings, mut pilots) = setup(&trial, &roster);
    let work = || measure(catalog.clone(), settings, &mut pilots, trial.limit);
    let (row, detail) = if instrument {
        #[cfg(feature = "native-profile")]
        {
            let (attempt, profile) =
                _np_rules_native::game::profile::capture(work).map_err(|e| e.to_string())?;
            (
                attempt,
                serde_json::to_value(profile).map_err(|e| e.to_string())?,
            )
        }
        #[cfg(not(feature = "native-profile"))]
        return Err("profile requires the native-profile feature".into());
    } else {
        (work(), Value::Null)
    };
    emit(
        out,
        json!({
            "type":"single_game", "format":1, "instrumented":instrument,
            "debug_assertions":cfg!(debug_assertions), "catalog":catalog.fingerprint(),
            "seed":trial.seed,"first":trial.first,"decks":trial.decks,"policies":trial.pilots,
            "budget":trial.limit,"decisions":row.decisions,"turns":row.turns,
            "game_ms":ms(row.wall()),"creation_ms":ms(row.creation),"execution_ms":ms(row.execution),
            "stop":row.stop(),"outcome":row.outcome,"error":row.error,"timing":detail
        }),
    )?;
    Ok(match row.stop() {
        "terminal" => 0,
        "budget" => 2,
        _ => 1,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::state::SeatId;
    use std::collections::BTreeSet;

    fn arguments() -> Vec<String> {
        "pack 23 2 100 bounded-combat-v7,bounded-combinations-v6,bounded-aggro-v1,bounded-tactics-v2 A B C D"
            .split_whitespace().map(str::to_owned).collect()
    }

    #[test]
    fn every_deck_starts_in_every_seat_against_identical_seeds() {
        let (trial, count) = plan(arguments()).expect("valid plan");
        let mut seen = BTreeSet::new();
        for i in 0..count * CELLS {
            let (game, slots) = schedule(&trial, i);
            for (seat, slot) in slots.into_iter().enumerate() {
                assert!(seen.insert((game.seed, seat, slot, game.first)));
                assert_eq!(trial.pilots[slot], game.pilots[seat]);
                assert_eq!(trial.decks[slot], game.decks[seat]);
            }
        }
        assert_eq!(seen.len(), 128);
        assert_eq!(schedule(&trial, 16).0.seed, 24);
    }

    #[test]
    fn bounded_seed_range_and_exact_pod_size() {
        let mut args = arguments();
        args[2] = "0".into();
        assert!(plan(args.clone()).is_err());
        args[1] = u64::MAX.to_string();
        args[2] = "2".into();
        assert!(plan(args.clone()).is_err());
        args[2] = "1".into();
        assert!(plan(args.clone()).is_ok());
        args.pop();
        assert!(plan(args).is_err());
    }

    #[test]
    fn failed_or_truncated_games_cannot_inflate_throughput_or_wins() {
        let mut stats = Summary::default();
        let slots = [2, 3, 0, 1];
        stats.add(
            Attempt {
                decisions: 100,
                execution: Duration::from_millis(1),
                ..Attempt::default()
            },
            slots,
        );
        assert_eq!(stats.status(), 2);
        stats.add(
            Attempt {
                error: Some("fault".into()),
                ..Attempt::default()
            },
            slots,
        );
        assert_eq!(stats.status(), 1);
        assert!(stats.report()["terminal_only"]["game_ms"].is_null());
        assert!(stats.report()["terminal_only"]["games_per_second"].is_null());
        for (delay, result) in [(3, GameResult::Winner(SeatId(1))), (1, GameResult::Draw)] {
            stats.add(
                Attempt {
                    outcome: Some(result),
                    execution: Duration::from_secs(delay),
                    creation: Duration::from_secs(1),
                    decisions: 40,
                    ..Attempt::default()
                },
                slots,
            );
        }
        let report = stats.report();
        assert_eq!(report["attempts"], 4);
        assert_eq!(report["wins_by_input_slot"], json!([0, 0, 0, 1]));
        assert_eq!(report["draws"], 1);
        assert_eq!(report["all_decisions"], 180);
        assert_eq!(report["terminal_only"]["decisions_per_second"], 20.);
        assert_eq!(report["terminal_only"]["game_ms"]["median"], 3_000.);
        assert_eq!(report["terminal_only"]["game_ms"]["p95"], 4_000.);
    }
}
