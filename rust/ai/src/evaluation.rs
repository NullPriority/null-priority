//! Synchronous CPU reference evaluator and checked batch boundary.
use super::{ACTION_VERSION, ActionKind, Error, Input, OBSERVATION_VERSION};

#[derive(Clone, Debug, PartialEq)]
pub struct Scores {
    /// Batch-local row number. Never a game, seat or decision identifier.
    pub row: usize,
    pub logits: Vec<f32>,
    /// Independent estimates in [-1, 1], aligned with Input::seats.
    pub seat_values: Vec<f32>,
}

pub trait Evaluator: Send + Sync {
    /// Supported (observation, action) schema versions.
    fn versions(&self) -> (u16, u16);
    fn evaluate(&self, rows: &[Input]) -> Result<Vec<Scores>, Error>;
}

/// Reject the entire batch on a mismatched response, including reordering.
pub fn evaluate_checked(model: &dyn Evaluator, rows: &[Input]) -> Result<Vec<Scores>, Error> {
    if model.versions() != (OBSERVATION_VERSION, ACTION_VERSION) {
        return Err(Error::WrongEncoding);
    }
    if rows
        .iter()
        .any(|r| !(2..=6).contains(&r.seats.len()) || r.offers.is_empty())
    {
        return Err(Error::WrongShape);
    }
    let output = model.evaluate(rows)?;
    if output.len() != rows.len() {
        return Err(Error::WrongBatchLength);
    }
    for (index, (row, scores)) in rows.iter().zip(&output).enumerate() {
        if scores.row != index {
            return Err(Error::WrongRow);
        }
        if scores.logits.len() != row.offers.len() || scores.seat_values.len() != row.seats.len() {
            return Err(Error::WrongShape);
        }
        if scores.logits.iter().any(|s| !s.is_finite())
            || scores.seat_values.iter().any(|s| !(-1.0..=1.0).contains(s))
        {
            return Err(Error::InvalidScore);
        }
    }
    Ok(output)
}

/// Deterministic plumbing baseline, not a trained model or a move selector.
/// Ranks only top-level action kinds. Estimates each seat independently from
/// visible material, without a two-player sign inversion.
pub struct CpuBaseline;

impl Evaluator for CpuBaseline {
    fn versions(&self) -> (u16, u16) {
        (OBSERVATION_VERSION, ACTION_VERSION)
    }

    fn evaluate(&self, rows: &[Input]) -> Result<Vec<Scores>, Error> {
        Ok(rows
            .iter()
            .enumerate()
            .map(|(row, input)| {
                let logits = input
                    .offers
                    .iter()
                    .map(|offer| match offer.kind {
                        ActionKind::Concede => -10.0,
                        ActionKind::UndoMana => -1.0,
                        ActionKind::Pass | ActionKind::Mulligan
                        | ActionKind::ExileForLater | ActionKind::TurnFaceUp | ActionKind::UnlockRoom => 0.0,
                        ActionKind::Keep | ActionKind::PlayLand => 3.0,
                        ActionKind::Cast => 2.0,
                        ActionKind::Activate
                        | ActionKind::DeclareAttackers
                        | ActionKind::DeclareBlockers
                        | ActionKind::AssignCombatDamage
                        | ActionKind::CommanderZone
                        | ActionKind::ChooseTriggerTargets
                        | ActionKind::Choose => 1.0,
                    })
                    .collect();
                let seat_values = input
                    .seats
                    .iter()
                    .map(|seat| {
                        if seat.eliminated {
                            return -1.0;
                        }
                        let material = seat.life as f32
                            + 2.0 * seat.battlefield_count as f32
                            + seat.hand_count as f32
                            - 4.0 * seat.poison as f32;
                        material / (40.0 + material.abs())
                    })
                    .collect();
                Scores {
                    row,
                    logits,
                    seat_values,
                }
            })
            .collect())
    }
}
