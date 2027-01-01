//! Isolated changes to one target or one attacker within an issued
//! offer. The executed activation, tie state and other
//! policy memory are identical at the decision boundary. Later decisions
//! follow the original pilots, not a script of future player commands.
use super::{Catalog, Policy, Trial, review};
use _np_rules_native::game::{
    Command, Game,
    state::Snapshot,
    wire::{Action, ChoiceValue, Decision},
};
use serde_json::{Value, json};
use std::sync::Arc;

fn domain<'a>(d: &'a Decision, cmd: &Command) -> Result<(&'a [ChoiceValue], usize, usize), String> {
    let offer = &d.offers[review::chosen_index(d, cmd)?];
    if !matches!(
        offer.action,
        Action::Activate { .. } | Action::Cast { .. } | Action::ChooseTriggerTargets { .. }
    ) {
        return Err("expected a spell, activation or triggered nomination".into());
    }
    let mut targets = offer.choices.iter().filter(|s| {
        s.options
            .iter()
            .any(|v| matches!(v, ChoiceValue::Target { .. }))
    });
    let slot = targets.next().ok_or("no target")?;
    if targets.next().is_some()
        || slot.min != 1
        || slot.max != 1
        || slot.options.len() > 256
        || !slot
            .options
            .iter()
            .all(|v| matches!(v, ChoiceValue::Target { .. }))
    {
        return Err("requires one exact target slot with at most 256 candidates".into());
    }
    let pos = cmd
        .selection
        .choices
        .iter()
        .position(|c| c.slot == slot.id)
        .ok_or("missing selection")?;
    let [chosen] = cmd.selection.choices[pos].values.as_slice() else {
        return Err("missing single target".into());
    };
    let original = slot
        .options
        .iter()
        .position(|v| v == chosen)
        .ok_or("unissued selected target")?;
    Ok((&slot.options, pos, original))
}

// Preserve the exact submitted offer and all unrelated choices. The
// scheduler rechecks whole-declaration legality after changing one attacker.
fn attack_alternatives(d: &Decision, cmd: &Command) -> Result<Vec<(Command, Value)>, String> {
    use _np_rules_native::game::wire::{ChoiceInput, Target};
    let offer = &d.offers[review::chosen_index(d, cmd)?];
    if offer.action != Action::DeclareAttackers || offer.choices.len() > 64 {
        return Err("expected at most 64 ordinary attackers".into());
    }
    let mut branches = Vec::new();
    let mut selected = cmd.selection.choices.iter().peekable();
    let mut n = 0;
    for slot in &offer.choices {
        if slot.min > 1
            || slot.max != 1
            || slot.options.is_empty()
            || slot.options.len() > 6
            || !slot.options.iter().all(|o| {
                matches!(
                    o,
                    ChoiceValue::Target {
                        target: Target::Player { .. }
                    }
                )
            })
        {
            return Err("unsupported attack slot".into());
        }
        let picked = if selected.peek().is_some_and(|p| p.slot == slot.id) {
            let [value] = selected.next().unwrap().values.as_slice() else {
                return Err("ambiguous attack selection".into());
            };
            Some(
                slot.options
                    .iter()
                    .position(|o| o == value)
                    .ok_or("unknown attack target")?,
            )
        } else {
            if slot.min != 0 {
                return Err("missing required attack".into());
            }
            None
        };
        for other in (0..slot.options.len())
            .map(Some)
            .chain((slot.min == 0).then_some(None))
        {
            if other == picked {
                continue;
            }
            if branches.len() == 128 {
                return Err("attack alternative budget exceeded".into());
            }
            let mut proposed = cmd.clone();
            if picked.is_some() {
                proposed.selection.choices.remove(n);
            }
            if let Some(target) = other {
                proposed.selection.choices.insert(
                    n,
                    ChoiceInput {
                        slot: slot.id.clone(),
                        values: vec![slot.options[target].clone()],
                    },
                );
            }
            let choice = |index: Option<usize>| index.map(|i| &slot.options[i]);
            branches.push((
                proposed,
                json!({"slot":slot.id,"from":choice(picked),"to":choice(other)}),
            ));
        }
        n += usize::from(picked.is_some());
    }
    if selected.next().is_some() {
        return Err("unmatched attack choice".into());
    }
    Ok(branches)
}

pub(super) fn evaluate(
    index: usize,
    before: Snapshot,
    catalog: &Arc<Catalog>,
    trial: &Trial,
    pilots_after: &[Policy],
    issued: &Decision,
    actual: &Command,
) -> Result<Value, String> {
    let (mut result, alternatives) = if issued.offers[review::chosen_index(issued, actual)?].action
        == Action::DeclareAttackers
    {
        let branches = attack_alternatives(issued, actual)?;
        let changes: Vec<_> = branches.iter().map(|(_, info)| info).collect();
        let data = json!({"index":index,"actor":issued.actor,"offer_id":actual.offer_id,
            "kind":"one_attacker","changes":changes});
        (
            data,
            branches
                .into_iter()
                .enumerate()
                .map(|(i, (cmd, _))| (i, cmd))
                .collect::<Vec<_>>(),
        )
    } else {
        let (options, pos, original) = domain(issued, actual)?;
        let data = json!({"index":index,"actor":issued.actor,"offer_id":actual.offer_id,
        "slot":actual.selection.choices[pos].slot,"original":original,"size":options.len()});
        let cmds = options
            .iter()
            .enumerate()
            .filter(|(i, _)| *i != original)
            .map(|(candidate, v)| {
                let mut cmd = actual.clone();
                cmd.selection.choices[pos].values[0] = v.clone();
                (candidate, cmd)
            })
            .collect();
        (data, cmds)
    };
    let mut outcomes = Vec::new();
    for (candidate, cmd) in alternatives {
        let mut branch =
            Game::restore(catalog.clone(), before.clone()).map_err(|e| e.to_string())?;
        // An individually offered value can conflict with other choices or
        // a payment. Report the rejection and never relax validation.
        if let Err(e) = branch.submit(&cmd) {
            if branch.snapshot() != before {
                return Err("rejected target changed state".into());
            }
            outcomes.push(json!({"candidate":candidate,"stop":"rejected","reason":e.to_string()}));
            continue;
        }
        let mut pilots = pilots_after
            .iter()
            .zip(&trial.pilots)
            .map(|(pilot, version)| {
                pilot
                    .fork_for_comparison(*version)
                    .ok_or("missing strategy memory")
            })
            .collect::<Result<Vec<_>, _>>()?;
        let mut decisions = index + 1;
        let mut fault = None;
        while !branch.is_over() && decisions < trial.limit {
            let actor = branch.decision_owner().ok_or("no branch actor")?;
            match branch.submit_pilot(actor, &mut pilots[usize::from(actor.0)]) {
                Ok(Some(_)) => decisions += 1,
                Ok(None) => {
                    fault = Some("live decision skipped".to_owned());
                    break;
                }
                Err(e) => {
                    fault = Some(e.to_string());
                    break;
                }
            }
        }
        let stop = if fault.is_some() {
            "fault"
        } else if branch.is_over() {
            "terminal"
        } else {
            "budget"
        };
        outcomes.push(json!({"candidate":candidate,"stop":stop,"decisions":decisions,"outcome":branch.trusted_state().result(),"reason":fault}));
    }
    result["branches"] = Value::Array(outcomes);
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::{
        state::SeatId,
        wire::{
            ChoiceInput, ChoiceSlot, DecisionId, DecisionKind, Offer, OfferId, Selection, Target,
        },
    };

    #[test]
    fn attack_branch_changes_one_slot_without_losing_the_issued_order() {
        let player = |seat| ChoiceValue::Target {
            target: Target::Player { seat: SeatId(seat) },
        };
        let mut decision = Decision {
            actor: SeatId(0),
            revision: 7,
            id: DecisionId(2),
            kind: DecisionKind::Choice,
            offers: vec![Offer {
                id: OfferId(3),
                action: Action::DeclareAttackers,
                choices: ["a", "b", "c"]
                    .iter()
                    .map(|id| ChoiceSlot {
                        id: id.to_string(),
                        min: 0,
                        max: 1,
                        options: vec![player(1), player(2)],
                    })
                    .collect(),
            }],
        };
        let mut actual = Command {
            pilot: decision.actor,
            expected_revision: 7,
            decision_id: decision.id,
            offer_id: OfferId(3),
            selection: Selection {
                choices: ["b", "c"]
                    .iter()
                    .map(|s| ChoiceInput {
                        slot: s.to_string(),
                        values: vec![player(1)],
                    })
                    .collect(),
            },
        };
        let choices = attack_alternatives(&decision, &actual).unwrap();
        assert_eq!(choices.len(), 6);
        let list = |c: &Command| {
            c.selection
                .choices
                .iter()
                .map(|o| o.slot.clone())
                .collect::<Vec<_>>()
        };
        assert_eq!(list(&choices[0].0), ["a", "b", "c"]);
        assert_eq!(list(&choices[2].0), ["b", "c"]);
        assert_eq!(choices[2].0.selection.choices[0].values, vec![player(2)]);
        assert_eq!(list(&choices[3].0), ["c"]);
        assert_eq!(list(&choices[5].0), ["b"]);
        assert_eq!(list(&actual), ["b", "c"]);
        decision.offers[0].choices[1].min = 1;
        assert_eq!(attack_alternatives(&decision, &actual).unwrap().len(), 5);
        decision.offers[0].choices[0].min = 1;
        assert!(attack_alternatives(&decision, &actual).is_err());
        decision.offers[0].choices[0].min = 0;
        actual.selection.choices[0].values[0] = player(3);
        assert!(attack_alternatives(&decision, &actual).is_err());
    }

    #[test]
    fn reject_optional_multiple_and_foreign_targets() {
        let a = SeatId(0);
        let target = ChoiceValue::Target {
            target: Target::Player { seat: SeatId(1) },
        };
        let mut d = Decision {
            actor: a,
            revision: 0,
            id: DecisionId(1),
            kind: DecisionKind::Choice,
            offers: vec![Offer {
                id: OfferId(0),
                action: Action::ChooseTriggerTargets {
                    ability: "trigger".into(),
                },
                choices: vec![ChoiceSlot {
                    id: "target_0".into(),
                    min: 1,
                    max: 1,
                    options: vec![target.clone()],
                }],
            }],
        };
        let mut cmd = Command {
            pilot: a,
            expected_revision: 0,
            decision_id: d.id,
            offer_id: OfferId(0),
            selection: Selection {
                choices: vec![ChoiceInput {
                    slot: "target_0".into(),
                    values: vec![target],
                }],
            },
        };
        assert!(domain(&d, &cmd).is_ok());
        d.offers[0].choices[0].min = 0;
        assert!(domain(&d, &cmd).is_err());
        d.offers[0].choices[0].min = 1;
        d.offers[0].choices[0].max = 2;
        assert!(domain(&d, &cmd).is_err());
        d.offers[0].choices[0].max = 1;
        cmd.pilot = SeatId(2);
        assert!(domain(&d, &cmd).is_err());
    }
}
