//! A small independent baseline for reviewing *offers* before play.
//!
//! The actor's observation is the only input. Each term is a signed integer
//! prior. Equal logits express indifference. We deliberately do not resolve
//! targets, payments, combat assignments, alternate faces or hidden effects.
//! Seat values are bounded material estimates, not win probabilities.

use super::{
    ACTION_VERSION, ActionKind, Error, Evaluator, Input, OBSERVATION_VERSION, OfferFeatures,
    OptionShape, Scores, SeatFeatures,
};
use _np_rules_native::game::scheduler::Step;
use serde::Serialize;

/// Change when weights, feature semantics or scale change.
pub const COACH_VERSION: &str = "actor-coach-v1";

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Term {
    pub reason: &'static str,
    pub points: i32,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct OfferScore {
    pub index: usize,
    pub logit: f32,
    pub terms: Vec<Term>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct SeatScore {
    /// Zero denotes the actor. Remaining entries follow current turn direction.
    pub relative_index: usize,
    pub value: f32,
    pub eliminated: bool,
    pub points: i32,
    pub terms: Vec<Term>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Explanation {
    pub version: &'static str,
    pub logits: Vec<f32>,
    pub seat_values: Vec<f32>,
    pub offers: Vec<OfferScore>,
    pub seats: Vec<SeatScore>,
}

#[derive(Default)]
struct Terms(Vec<Term>);

impl Terms {
    fn add(&mut self, reason: &'static str, points: i32) {
        self.0.push(Term { reason, points });
    }

    fn total(&self) -> i32 {
        // Each bounded contribution occurs at most once per offer or seat.
        self.0.iter().map(|term| term.points).sum()
    }
}

fn material(index: usize, seat: &SeatFeatures, pressure: u32) -> SeatScore {
    let mut terms = Terms::default();
    if seat.eliminated {
        terms.add("eliminated", -100);
    } else {
        let board = &seat.board;
        terms.add("life_above_twenty", seat.life.clamp(-20, 80) - 20);
        terms.add("poison", -6 * seat.poison.min(10) as i32);
        terms.add("hand", 3 * seat.hand_count.min(12) as i32);
        terms.add("land_development", 2 * board.lands.min(10) as i32);
        terms.add("creature_power", 2 * board.creature_power.min(40) as i32);
        terms.add("flying_power", board.flying_power.min(15) as i32);
        terms.add(
            "untapped_creatures",
            board.untapped_creatures.min(12) as i32,
        );
        terms.add("largest_opposing_power", -(pressure.min(40) as i32));
        if board.incoming_power > 0 {
            terms.add("attack_exposure", -(board.incoming_power.min(40) as i32));
        }
        if seat.library_count <= 2 {
            terms.add("short_library", -5 * (3 - seat.library_count as i32));
        }
    }
    let points = terms.total();
    let value = if seat.eliminated {
        -1.0
    } else {
        let raw = points as f32;
        raw / (100.0 + raw.abs())
    };
    SeatScore {
        relative_index: index,
        value,
        eliminated: seat.eliminated,
        points,
        terms: terms.0,
    }
}

fn opening(input: &Input, keep: bool, terms: &mut Terms) {
    let size = input.seats[0].hand_count;
    let direction = if keep { 1 } else { -1 };
    match input.hand_lands {
        None => terms.add("incomplete_hand", 0),
        Some(_) if size <= 3 => terms.add("preserve_small_hand", direction * 6),
        Some(lands) if lands == 0 || lands == size => terms.add("one_sided_hand", direction * -10),
        Some(lands) if lands == 1 || size - lands == 1 => terms.add("skewed_hand", direction * -3),
        Some(_) => terms.add("balanced_hand", direction * 8),
    }
}

fn score_offer(index: usize, offer: &OfferFeatures, input: &Input, pressure: u32) -> OfferScore {
    let actor = &input.seats[0];
    let threatened = actor.life <= 8
        || actor.poison >= 7
        || (pressure > 0 && pressure >= actor.life.max(0) as u32);
    let mut terms = Terms::default();
    match offer.kind {
        ActionKind::Keep | ActionKind::Mulligan => {
            opening(input, offer.kind == ActionKind::Keep, &mut terms)
        }
        ActionKind::Concede => terms.add("avoid_concession", -100),
        ActionKind::UndoMana => terms.add("avoid_undo_cycle", -8),
        ActionKind::Pass => {
            terms.add("pass", 0);
            if input.stack_depth > 0 && !input.opposing_stack {
                terms.add("allow_own_stack_to_resolve", 5);
            }
        }
        ActionKind::PlayLand => {
            terms.add("develop_mana", 18);
            if actor.board.lands < 4 {
                terms.add("early_land", 10);
            }
        }
        ActionKind::ExileForLater | ActionKind::TurnFaceUp | ActionKind::UnlockRoom => terms.add("unvalued_special_action", 0),
        ActionKind::Cast | ActionKind::Activate => {
            match offer.kind {
                ActionKind::Cast => terms.add("cast", 6),
                // An action label alone does not establish any payoff. In
                // particular, an unneeded mana activation must not manufacture
                // a disagreement with passing priority.
                _ if offer.slots.is_empty() => terms.add("unvalued_activation", 0),
                _ => terms.add("activate", 3),
            }
            if let Some(source) = offer.cast_source.filter(|s| s.creature) {
                terms.add(
                    "creature_body",
                    (source.power.min(8) + source.toughness.min(8)) as i32,
                );
                if source.flying && source.power > 0 {
                    terms.add("evasion", 2);
                }
                if source.haste && actor.active && input.step == Step::PrecombatMain {
                    terms.add("immediate_attack_potential", 4);
                }
                if threatened && actor.board.untapped_creatures == 0 && source.toughness > 0 {
                    terms.add("need_presence", 6);
                }
            }
            let mut stack_target = false;
            let mut object_cost = false;
            for slot in &offer.slots {
                stack_target |= slot.options.contains(&OptionShape::Stack);
                object_cost |= slot.min > 0
                    && !slot.options.is_empty()
                    && slot
                        .options
                        .iter()
                        .all(|o| matches!(o, OptionShape::CostObject));
            }
            if stack_target && input.opposing_stack {
                terms.add("response_window", if threatened { 9 } else { 4 });
            }
            if object_cost {
                terms.add("mandatory_object_cost", -4);
            }
        }
        ActionKind::DeclareBlockers => {
            terms.add("assign_blockers", 1);
            if actor.board.incoming_power > 0 {
                terms.add("attack_exposure", actor.board.incoming_power.min(20) as i32);
            }
        }
        ActionKind::DeclareAttackers | ActionKind::AssignCombatDamage => {
            terms.add("combat_assignment", 1)
        }
        ActionKind::CommanderZone | ActionKind::ChooseTriggerTargets | ActionKind::Choose => {
            terms.add("continuation", 1)
        }
    }
    OfferScore {
        index,
        logit: terms.total() as f32,
        terms: terms.0,
    }
}

fn opposing_power(input: &Input, index: usize) -> u32 {
    input
        .seats
        .iter()
        .enumerate()
        .filter(|(i, seat)| *i != index && !seat.eliminated)
        .map(|(_, seat)| seat.board.creature_power)
        .max()
        .unwrap_or_default()
}

/// Report contributions in the original offer order and actor-relative seat order.
/// All exposed numbers are derived from bounded inputs, including extreme life,
/// poison, token counts and effect ranges.
pub fn explain(input: &Input) -> Result<Explanation, Error> {
    if !(2..=6).contains(&input.seats.len())
        || input.offers.is_empty()
        || input.seats[0].eliminated
        || input
            .hand_lands
            .is_some_and(|count| count > input.seats[0].hand_count)
        || (input.opposing_stack && input.stack_depth == 0)
        || input
            .offers
            .iter()
            .any(|offer| offer.cast_source.is_some() && offer.kind != ActionKind::Cast)
    {
        return Err(Error::WrongShape);
    }
    let pressure = opposing_power(input, 0);
    let offers: Vec<_> = input
        .offers
        .iter()
        .enumerate()
        .map(|(i, offer)| score_offer(i, offer, input, pressure))
        .collect();
    let seats: Vec<_> = input
        .seats
        .iter()
        .enumerate()
        .map(|(i, seat)| material(i, seat, opposing_power(input, i)))
        .collect();
    Ok(Explanation {
        version: COACH_VERSION,
        logits: offers.iter().map(|o| o.logit).collect(),
        seat_values: seats.iter().map(|s| s.value).collect(),
        offers,
        seats,
    })
}

/// Batch-compatible version of the same actor-only reviewer.
pub struct ActorCoach;

impl Evaluator for ActorCoach {
    fn versions(&self) -> (u16, u16) {
        (OBSERVATION_VERSION, ACTION_VERSION)
    }

    fn evaluate(&self, rows: &[Input]) -> Result<Vec<Scores>, Error> {
        rows.iter()
            .enumerate()
            .map(|(row, input)| {
                let report = explain(input)?;
                Ok(Scores {
                    row,
                    logits: report.logits,
                    seat_values: report.seat_values,
                })
            })
            .collect()
    }
}
