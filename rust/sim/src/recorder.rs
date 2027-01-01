//! The engine thread moves accepted commands, issued offers and events to a
//! bounded FIFO. It never waits on disk, JSON, evaluation or replay. The
//! consumer reconstructs each seat view from a separate deterministic game.
//! A slow/disconnected consumer invalidates certification, never gameplay.
use super::{Trial, emit, review};
use _np_rules_native::game::{
    Catalog, Command, Game, Transition, Viewer,
    policy::{DecisionTrace, Policy},
    state::DeckSetup,
    wire::Decision,
};
use np_ai::{COACH_VERSION, encode, explain};
use serde_json::json;
use std::{
    io::Write,
    sync::{
        Arc,
        mpsc::{self, SyncSender, TrySendError},
    },
    time::{Duration, Instant},
};

const MAX_PENDING: usize = 4096;

struct Frame {
    index: usize,
    issued: Decision,
    cmd: Command,
    transition: Transition,
    policy_trace: DecisionTrace,
}

struct Finished {
    game: Game,
    count: usize,
    elapsed: Duration,
    incomplete: Option<String>,
}

/// A saturated queue stops capture at the first missing record. Continue
/// playing and fail the trace explicitly rather than emitting a gapped log.
fn enqueue<T>(tx: &SyncSender<T>, item: T, index: usize) -> Result<(), String> {
    tx.try_send(item).map_err(|error| match error {
        TrySendError::Full(_) => format!("capture queue full at {index}"),
        TrySendError::Disconnected(_) => format!("capture disconnected at {index}"),
    })
}

fn play(
    catalog: Arc<Catalog>,
    setup: DeckSetup,
    mut pilots: Vec<Policy>,
    limit: usize,
    tx: SyncSender<Frame>,
) -> Result<Finished, String> {
    let begin = Instant::now();
    let mut game = Game::create(catalog, setup).map_err(|e| e.to_string())?;
    let mut count = 0;
    let mut incomplete = None;
    while !game.is_over() && count < limit {
        let seat = game.decision_owner().ok_or("no decision owner")?;
        let policy = pilots
            .get_mut(usize::from(seat.0))
            .ok_or("actor outside roster")?;
        let (cmd, transition, issued) = game
            .submit_pilot_recorded(seat, policy)
            .map_err(|e| format!("attempt {count}, seat {}: {e}", seat.0))?
            .ok_or("pilot skipped a live decision")?;
        if incomplete.is_none() {
            let policy_trace = policy
                .take_decision_trace()
                .ok_or("missing accepted policy trace")?;
            if let Err(error) = enqueue(
                &tx,
                Frame {
                    index: count,
                    issued,
                    cmd,
                    transition,
                    policy_trace,
                },
                count,
            ) {
                incomplete = Some(error);
                for pilot in &mut pilots {
                    pilot.disable_decision_trace();
                }
            }
        }
        count += 1;
    }
    let elapsed = begin.elapsed();
    if std::env::var_os("NP_SIM_TIMING").is_some() {
        eprintln!(
            "{}",
            json!({"type":"play_finished","game_ms":elapsed.as_secs_f64()*1000.0,"decisions":count,"terminal":game.is_over()})
        );
    }
    Ok(Finished {
        game,
        count,
        elapsed,
        incomplete,
    })
}

fn consume(
    out: &mut impl Write,
    trial: &Trial,
    replay: &mut Game,
    frame: Frame,
    count: usize,
    include_position: bool,
) -> Result<(), String> {
    let Frame {
        index,
        issued,
        cmd,
        transition,
        policy_trace,
    } = frame;
    let actor = cmd.pilot;
    if index != count || replay.decision_owner() != Some(actor) {
        return Err(format!("actor or sequence mismatch at {count}"));
    }
    let view = replay
        .observe(Viewer::Seat(actor))
        .map_err(|e| e.to_string())?;
    let d = view.decision.as_ref().ok_or("actor lacks a decision")?;
    if d != &issued {
        return Err(format!("issued decision mismatch at {count}"));
    }
    // Encode only the acting seat before submitting the command. Neither
    // the command nor its effect is an input to the independent scorer.
    let input = encode(&view, actor).map_err(|e| e.to_string())?;
    let scores = explain(&input).map_err(|e| e.to_string())?;
    review::check_shadow(&scores, d.offers.len(), input.seats.len())?;
    let chosen = review::chosen_index(d, &cmd)?;
    if policy_trace.chosen_index != chosen
        || policy_trace.offers.len() != d.offers.len()
        || policy_trace.offers.iter().enumerate().any(|(index, item)| {
            item.index != index || (item.status == "chosen") != (index == chosen)
        })
    {
        return Err(format!(
            "policy trace and committed command disagree at {count}"
        ));
    }
    let check = replay.submit(&cmd).map_err(|e| e.to_string())?;
    if serde_json::to_vec(&check).map_err(|e| e.to_string())?
        != serde_json::to_vec(&transition).map_err(|e| e.to_string())?
    {
        return Err(format!("event or revision mismatch at {count}"));
    }
    let kinds: Vec<_> = input
        .offers
        .iter()
        .map(|o| format!("{:?}", o.kind))
        .collect();
    let mut record = json!({"type":"decision","index":count,"actor":actor.0,"turn":input.turn,
            "step":format!("{:?}",input.step),"revision":d.revision,"decision_id":d.id,
            "policy":trial.pilots[usize::from(actor.0)],"policy_trace":policy_trace,
            "offer_ids":d.offers.iter().map(|offer| offer.id).collect::<Vec<_>>(),
            "offer_kinds":kinds,"shadow_logits":scores.logits,"shadow_values_actor_first":scores.seat_values,
            "shadow":scores,"replay_verified":true,
            "chosen_index":chosen,"command":cmd,"events":transition.events.len(),"after":transition.revision});
    record["review"] = review::context(&view, d, &cmd, include_position);
    emit(out, record)?;
    Ok(())
}

pub(super) fn run(trial: Trial, out: &mut impl Write) -> Result<(), String> {
    let catalog = super::load(&trial.path)?;
    let roster = super::registered(&catalog, &trial.decks)?;
    let (setup, mut pilots) = super::setup(&trial, &roster);
    for pilot in &mut pilots {
        pilot.enable_decision_trace();
    }
    let (tx, rx) = mpsc::sync_channel(MAX_PENDING);
    let live_catalog = Arc::clone(&catalog);
    let live_setup = setup.clone();
    let limit = trial.limit;
    let begin = Instant::now();
    std::thread::scope(|scope| -> Result<(), String> {
        let worker = std::thread::Builder::new()
            .name("np-play".into())
            .stack_size(32 * 1024 * 1024)
            .spawn_scoped(scope, move || {
                play(live_catalog, live_setup, pilots, limit, tx)
            })
            .map_err(|e| e.to_string())?;
        let mut replay = Game::create(Arc::clone(&catalog), setup).map_err(|e| e.to_string())?;
        emit(
            out,
            json!({"type":"trial","format":2,"catalog":catalog.fingerprint(),
        "schema":catalog.schema_version(),"provenance":catalog.provenance(),
        "observation":np_ai::OBSERVATION_VERSION,
        "actions":np_ai::ACTION_VERSION,"seed":trial.seed,"first":trial.first,
        "policies":trial.pilots,"decks":trial.decks,"budget":trial.limit,
        "evaluation":COACH_VERSION, "evaluation_role":"shadow",
        "privacy":"private_actor_commands", "profile":"commander_review"}),
        )?;
        let include_position = std::env::var("NP_SIM_REVIEW_POSITION").as_deref() == Ok("1");
        let mut consumed = 0;
        for frame in rx {
            consume(out, &trial, &mut replay, frame, consumed, include_position)?;
            consumed += 1;
        }
        let Finished {
            game,
            count,
            elapsed,
            incomplete,
        } = worker.join().map_err(|_| "play worker panicked")??;
        if let Some(reason) = incomplete {
            return Err(format!(
                "{reason}, {count} played, {consumed} verified, recording incomplete"
            ));
        }
        if consumed != count {
            return Err("missing recorded decision".into());
        }
        if game.snapshot() != replay.snapshot() || game.is_over() != replay.is_over() {
            return Err("final snapshot mismatch".into());
        }
        let outcome = game.trusted_state().result();
        if game.is_over() != outcome.is_some() || (!game.is_over() && count != trial.limit) {
            return Err("inconsistent stop reason".into());
        }
        emit(
            out,
            json!({"type":"result","decisions":count,"stop":if game.is_over(){"terminal"}else{"budget"},
        "outcome":outcome,"replay_verified":true}),
        )?;
        out.flush().map_err(|e| e.to_string())?;
        if std::env::var_os("NP_SIM_TIMING").is_some() {
            let total = begin.elapsed();
            eprintln!(
                "{}",
                json!({"type":"verification_finished","total_ms":total.as_secs_f64()*1000.0,
            "tail_and_startup_ms":total.saturating_sub(elapsed).as_secs_f64()*1000.0,"decisions":count})
            );
        }
        Ok(())
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn stalled_writer_does_not_block_play_or_overwrite_a_record() {
        let (tx, rx) = mpsc::sync_channel(1);
        enqueue(&tx, 42, 0).unwrap();
        assert_eq!(enqueue(&tx, 43, 1).unwrap_err(), "capture queue full at 1");
        assert_eq!(rx.recv().unwrap(), 42);
        drop(rx);
        assert_eq!(
            enqueue(&tx, 44, 2).unwrap_err(),
            "capture disconnected at 2"
        );
    }
}
