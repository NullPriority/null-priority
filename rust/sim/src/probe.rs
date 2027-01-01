//! Single-decision interventions. For each requested index, restore the exact
//! game just before that decision. Change the acting policy for one play only.
//! The remainder of each game uses the original pilots, including their own
//! reaction to the accepted action. Outcomes are research observations only.
use super::{Policy, PolicyVersion, Trial, emit, load, parse, registered, setup};
use _np_rules_native::game::{
    Catalog, Command, Game,
    state::{GameResult, SeatId},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::BTreeSet,
    fs::File,
    io::{BufRead, BufReader, Write},
    sync::Arc,
};

#[derive(Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
enum Record {
    Trial {
        format: u16,
        catalog: String,
        policies: Vec<PolicyVersion>,
        seed: u64,
        first: u16,
        budget: usize,
        decks: Vec<String>,
    },
    Decision {
        index: usize,
        actor: u16,
        policy: PolicyVersion,
        command: Command,
        events: usize,
        after: u64,
        replay_verified: bool,
    },
    Result {
        decisions: usize,
        outcome: Option<GameResult>,
        stop: String,
        replay_verified: bool,
    },
}

fn indices(raw: &[String]) -> Result<BTreeSet<usize>, String> {
    if raw.is_empty() || raw.len() > 256 {
        return Err("expected 1 to 256 distinct decision indices".into());
    }
    let mut selected = BTreeSet::new();
    for s in raw {
        if !selected.insert(s.parse().map_err(|_| "invalid decision index")?) {
            return Err("duplicate decision".into());
        }
    }
    Ok(selected)
}

fn intervene(
    game: &Game,
    catalog: &Arc<Catalog>,
    trial: &Trial,
    pilots: &[Policy],
    index: usize,
    candidate: PolicyVersion,
) -> Result<Value, String> {
    let actor = game.decision_owner().ok_or("missing actor")?;
    let seat = usize::from(actor.0);
    let old = trial.pilots[seat];
    if old == candidate {
        return Err("candidate and incumbent must differ".into());
    }
    let mut branch =
        Game::restore(Arc::clone(catalog), game.snapshot()).map_err(|e| e.to_string())?;
    let mut forks: Vec<_> = pilots
        .iter()
        .enumerate()
        .map(|(i, p)| {
            let version = if i == seat {
                candidate
            } else {
                trial.pilots[i]
            };
            p.fork_for_comparison(version)
                .ok_or("incompatible comparison policy")
        })
        .collect::<Result<_, _>>()?;
    forks[seat].enable_decision_trace();
    let (cmd, _, issued) = branch
        .submit_pilot_recorded(actor, &mut forks[seat])
        .map_err(|e| e.to_string())?
        .ok_or("skipped alternative")?;
    let detail = forks[seat]
        .take_decision_trace()
        .ok_or("alternative trace missing")?;
    if detail.chosen_index != super::review::chosen_index(&issued, &cmd)? {
        return Err("candidate trace mismatch".into());
    }
    // Resume the same version, with tie advancement and activation memory
    // from the move actually made. No other pilot's memory has changed.
    forks[seat] = forks[seat]
        .fork_for_comparison(old)
        .ok_or("cannot resume original ranking")?;
    let mut count = index + 1;
    while !branch.is_over() && count < trial.limit {
        let who = branch.decision_owner().ok_or("missing branch actor")?;
        branch
            .submit_pilot(who, &mut forks[usize::from(who.0)])
            .map_err(|e| e.to_string())?
            .ok_or("skipped branch decision")?;
        count += 1;
    }
    Ok(
        json!({"index":index,"actor":actor.0,"command":cmd,"trace":detail,"decisions":count,
              "stop":if branch.is_over(){"terminal"}else{"budget"},"outcome":branch.trusted_state().result()}),
    )
}

pub(super) fn run(args: Vec<String>, out: &mut impl Write) -> Result<(), String> {
    let [path, file, policy, raw @ ..] = args.as_slice() else {
        return Err("np-sim probe PACK TRACE CANDIDATE INDEX [INDEX ...]".into());
    };
    let candidate = PolicyVersion::from_id(policy).ok_or("unknown policy")?;
    let scan = match raw {
        [flag, reference] if flag == "--against" => {
            let reference = PolicyVersion::from_id(reference).ok_or("unknown incumbent")?;
            if reference == candidate {
                return Err("incumbent cannot match challenger".into());
            }
            Some(reference)
        }
        _ => None,
    };
    let wanted = if scan.is_some() {
        BTreeSet::new()
    } else {
        indices(raw)?
    };
    replay(path, file, Some(candidate), scan, wanted, out)
}

pub(super) fn run_targets(args: Vec<String>, out: &mut impl Write) -> Result<(), String> {
    let [path, file, raw @ ..] = args.as_slice() else {
        return Err("np-sim targets PACK TRACE INDEX [INDEX ...]".into());
    };
    replay(path, file, None, None, indices(raw)?, out)
}

fn replay(
    path: &str,
    file: &str,
    candidate: Option<PolicyVersion>,
    scan: Option<PolicyVersion>,
    mut wanted: BTreeSet<usize>,
    out: &mut impl Write,
) -> Result<(), String> {
    let mut targets = Vec::new();
    let mut ratings = Vec::new();
    let catalog = load(path)?;
    let mut records = BufReader::new(File::open(file).map_err(|e| e.to_string())?)
        .lines()
        .map(|l| -> Result<Record, String> {
            let line = l.map_err(|e| e.to_string())?;
            serde_json::from_str(&line).map_err(|e| e.to_string())
        });
    let Record::Trial {
        format: 2,
        catalog: fingerprint,
        policies,
        seed,
        first,
        budget,
        decks,
    } = records.next().ok_or("empty trace")??
    else {
        return Err("expected v2 header".into());
    };
    if fingerprint != catalog.fingerprint() || policies.len() != decks.len() {
        return Err("wrong catalog or roster".into());
    }
    let mut config = vec![
        path.to_owned(),
        seed.to_string(),
        first.to_string(),
        budget.to_string(),
        policies
            .iter()
            .map(|p| p.id())
            .collect::<Vec<_>>()
            .join(","),
    ];
    config.extend(decks);
    let trial = parse(config)?;
    let roster = registered(&catalog, &trial.decks)?;
    let (setup, mut pilots) = setup(&trial, &roster);
    let mut game = Game::create(catalog.clone(), setup).map_err(|e| e.to_string())?;
    let mut comparisons = Vec::new();
    let mut count = 0;
    let mut finished = false;
    for item in records {
        if finished {
            return Err("trailing data after result".into());
        }
        match item? {
            Record::Decision {
                index,
                actor,
                policy,
                command,
                events,
                after,
                replay_verified: true,
            } if count == index
                && count < budget
                && game.decision_owner() == Some(SeatId(actor))
                && trial.pilots.get(usize::from(actor)) == Some(&policy) =>
            {
                let before =
                    (candidate.is_none() && wanted.remove(&index)).then(|| game.snapshot());
                if let Some(candidate) = candidate {
                    let compare = if scan == Some(policy) {
                        // The candidate sees only the position before this command.
                        // Price the original offer as well as the candidate's pick.
                        let (proposal, issued, trace) = np_ai::policy::preview_ranker(
                            &game,
                            SeatId(actor),
                            &pilots[usize::from(actor)],
                            candidate,
                        )
                        .map_err(|e| e.to_string())?
                        .ok_or("missing alternative selection")?;
                        let original_idx = super::review::chosen_index(&issued, &command)?;
                        let old = &trace.offers[original_idx];
                        let new = &trace.offers[trace.chosen_index];
                        let changed = proposal != command;
                        ratings.push(json!({"index":index,"actor":actor,"changed":changed,
                        "incumbent_offer":original_idx,"candidate_offer":trace.chosen_index,
                        "incumbent_score":old.score,"incumbent_status":old.status,
                        "candidate_score":new.score,"reason":new.reason}));
                        changed.then_some(proposal)
                    } else {
                        None
                    };
                    if wanted.remove(&index) || compare.is_some() {
                        // The challenger receives no reference to the recorded move.
                        let mut alternative =
                            intervene(&game, &catalog, &trial, &pilots, index, candidate)
                                .map_err(|err| format!("intervention at {index}: {err}"))?;
                        let changed = alternative["command"]
                            != serde_json::to_value(&command).map_err(|e| e.to_string())?;
                        alternative["changed"] = json!(changed);
                        if let Some(proposal) = compare
                            && alternative["command"]
                                != serde_json::to_value(proposal).map_err(|e| e.to_string())?
                        {
                            return Err(format!(
                                "preview disagrees with submitted alternative at {index}"
                            ));
                        }
                        comparisons.push(alternative);
                    }
                }
                let (actual, transition, issued) = game
                    .submit_pilot_recorded(SeatId(actor), &mut pilots[usize::from(actor)])
                    .map_err(|e| e.to_string())?
                    .ok_or("missing original move")?;
                if actual != command
                    || events != transition.events.len()
                    || after != transition.revision
                {
                    return Err(format!("original command drift at {index}"));
                }
                if let Some(snapshot) = before {
                    targets.push(
                        super::targets::evaluate(
                            index, snapshot, &catalog, &trial, &pilots, &issued, &actual,
                        )
                        .map_err(|e| format!("target {index}: {e}"))?,
                    );
                }
                count += 1;
            }
            Record::Result {
                decisions,
                outcome,
                stop,
                replay_verified: true,
            } if decisions == count
                && game.is_over()
                && stop == "terminal"
                && outcome == game.trusted_state().result() =>
            {
                finished = true
            }
            _ => return Err(format!("invalid original record at {count}")),
        }
    }
    if !finished || !wanted.is_empty() || (scan.is_some() && ratings.is_empty()) {
        return Err("missing original result or unknown intervention".into());
    }
    if candidate.is_none() {
        return emit(
            out,
            json!({"type":"target_comparisons","version":1,"catalog":fingerprint,
            "original_outcome":game.trusted_state().result(),"original_decisions":count,"decisions":targets}),
        );
    }
    // Nothing is emitted until the original policy reproduces the entire log.
    emit(
        out,
        json!({"type":"one_move_probes","version":1,"catalog":fingerprint,"candidate":candidate,
        "original_outcome":game.trusted_state().result(),"original_decisions":count,"probes":comparisons, "ratings":ratings,"incumbent":scan}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn require_unique_nonnegative_indices() {
        assert!(indices(&[]).is_err());
        assert!(indices(&["1".into(), "01".into()]).is_err());
        assert!(indices(&["-1".into()]).is_err());
        assert_eq!(
            indices(&["8".into(), "2".into()])
                .unwrap()
                .into_iter()
                .collect::<Vec<_>>(),
            [2, 8]
        );
    }
}
