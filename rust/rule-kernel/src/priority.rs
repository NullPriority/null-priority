//! Priority passing and the end of a consecutive pass round (CR 117.3d, 117.4).

pub mod window;
pub mod yield_policy;

/// The end-of-combat activation window is independent of who controls the source.
pub fn activation_end_combat_step_permitted(phase: &str, step: &str) -> bool {
    matches!((phase, step), ("combat", "end_combat"))
}

/// Exact parity with `type_line_has_card_type(type_line, "land")` on the left of `—`/`–`/`-`.
pub fn type_line_has_land_type(type_line: &str) -> bool {
    if type_line.contains("//") {
        return type_line.split("//").any(type_line_has_land_type);
    }
    let left = match type_line.find(['—', '–']) {
        Some(idx) => &type_line[..idx],
        None => match type_line.find('-') {
            Some(idx) => &type_line[..idx],
            None => type_line,
        },
    };
    left.split_whitespace()
        .any(|word| word.eq_ignore_ascii_case("land"))
}

/// Check whether an offer `id` string targets a concealed face-down exile source.
pub fn offer_id_targets_concealed(
    offer_id: &str,
    concealed: &std::collections::HashSet<String>,
) -> bool {
    let Some((operation, parameters)) = offer_id.split_once(':') else {
        return false;
    };
    if matches!(operation, "activate" | "play-land" | "cast") || operation.starts_with("cast-") {
        let target = parameters.split(':').next().unwrap_or(parameters);
        return concealed.contains(target);
    }
    false
}

#[derive(Debug, PartialEq, Eq)]
pub enum PriorityPassError {
    SeatDoesNotHavePriority,
    DuplicatePass,
    InvalidSeat,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum PriorityFollowup {
    GivePriority(String),
    ResolveStack,
    AdvanceStep,
}

#[derive(Debug, PartialEq, Eq)]
pub struct PriorityPassEvent {
    pub seat: String,
    /// WUBRGC counts only. Never capture source objects or payment restrictions.
    pub mana: [u64; 6],
}

impl PriorityPassEvent {
    pub const CODE: &str = "priority.pass";
    pub const IMPORTANCE: u8 = 0;

    pub fn snapshot(actor: &str, automatic: bool, mana: [u64; 6]) -> Option<Self> {
        announce_priority_pass(automatic, mana != [0; 6]).then(|| Self {
            seat: actor.to_owned(),
            mana,
        })
    }

    pub fn importance(&self) -> u8 {
        if self.mana == [0; 6] {
            Self::IMPORTANCE
        } else {
            1
        }
    }

    pub fn summary(&self) -> String {
        let mut summary = format!("{} passed priority.", self.seat);
        if self.mana != [0; 6] {
            let amounts = crate::mana_search::COLORS
                .into_iter()
                .zip(self.mana)
                .filter(|(_, count)| *count > 0)
                .map(|(symbol, count)| format!("{count} {symbol}"))
                .collect::<Vec<_>>();
            summary.push_str(&format!(" Unspent mana: {}.", amounts.join(", ")));
        }
        summary
    }
}

#[derive(Debug, PartialEq, Eq)]
pub struct PriorityTransition {
    pub followup: PriorityFollowup,
    pub event: Option<PriorityPassEvent>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PriorityRound {
    seat: Option<String>,
    passes: Vec<String>,
}

impl PriorityRound {
    pub fn new(seat: Option<String>, passes: Vec<String>) -> Self {
        Self { seat, passes }
    }

    pub fn seat(&self) -> Option<&str> {
        self.seat.as_deref()
    }

    pub fn passes(&self) -> &[String] {
        &self.passes
    }

    /// Record a pass. The enclosing game owner handles the next priority
    /// window, stack resolution, or step advancement as part of its transaction.
    pub fn pass(
        &mut self,
        actor: &str,
        turn_order: &[String],
        active_seats: &[String],
        stack_waiting: bool,
        automatic: bool,
    ) -> Result<PriorityTransition, PriorityPassError> {
        self.pass_with_mana(
            actor,
            turn_order,
            active_seats,
            stack_waiting,
            automatic,
            [0; 6],
        )
    }

    /// As for pass, with the actor's public pool at the time of commitment.
    pub fn pass_with_mana(
        &mut self,
        actor: &str,
        turn_order: &[String],
        active_seats: &[String],
        stack_waiting: bool,
        automatic: bool,
        mana: [u64; 6],
    ) -> Result<PriorityTransition, PriorityPassError> {
        if self.seat() != Some(actor) {
            return Err(PriorityPassError::SeatDoesNotHavePriority);
        }
        for (index, passed) in self.passes.iter().enumerate() {
            if passed == actor || self.passes[..index].contains(passed) {
                return Err(PriorityPassError::DuplicatePass);
            }
        }
        if actor.is_empty() || self.passes.iter().any(String::is_empty) {
            return Err(PriorityPassError::InvalidSeat);
        }

        let live: Vec<_> = turn_order
            .iter()
            .filter(|seat| active_seats.contains(seat))
            .map(String::as_str)
            .collect();
        if live.len() != active_seats.len() {
            return Err(PriorityPassError::InvalidSeat);
        }
        let passed: Vec<_> = self.passes.iter().map(String::as_str).collect();
        let followup =
            match plan_consecutive_pass(self.seat(), actor, &passed, &live, stack_waiting)? {
                RoundAdvance::GivePriority(seat) => PriorityFollowup::GivePriority(seat.into()),
                RoundAdvance::ResolveStack => PriorityFollowup::ResolveStack,
                RoundAdvance::AdvanceStep => PriorityFollowup::AdvanceStep,
            };
        match &followup {
            PriorityFollowup::GivePriority(next) => {
                self.passes.push(actor.to_owned());
                self.seat = Some(next.clone());
            }
            PriorityFollowup::ResolveStack | PriorityFollowup::AdvanceStep => {
                self.passes.clear();
                self.seat = None;
            }
        }
        let event = PriorityPassEvent::snapshot(actor, automatic, mana);
        Ok(PriorityTransition { followup, event })
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RoundAdvance<S> {
    GivePriority(S),
    ResolveStack,
    AdvanceStep,
}

/// Plans an admitted consecutive pass over the same directed live cohort.
/// Keeps the actual seat keys and checks the saved prefix before mutation.
pub fn plan_consecutive_pass<S: Copy + Eq>(
    holder: Option<S>,
    actor: S,
    passed: &[S],
    live: &[S],
    stack_waiting: bool,
) -> Result<RoundAdvance<S>, PriorityPassError> {
    if holder != Some(actor) {
        return Err(PriorityPassError::SeatDoesNotHavePriority);
    }
    let index = live
        .iter()
        .position(|seat| *seat == actor)
        .ok_or(PriorityPassError::InvalidSeat)?;
    if passed.len() >= live.len()
        || live
            .iter()
            .enumerate()
            .any(|(i, seat)| live[..i].contains(seat))
    {
        return Err(PriorityPassError::InvalidSeat);
    }
    if passed
        .iter()
        .enumerate()
        .any(|(i, seat)| *seat == actor || passed[..i].contains(seat))
    {
        return Err(PriorityPassError::DuplicatePass);
    }
    let first = (index + live.len() - passed.len()) % live.len();
    if passed
        .iter()
        .enumerate()
        .any(|(offset, seat)| live[(first + offset) % live.len()] != *seat)
    {
        return Err(PriorityPassError::InvalidSeat);
    }
    if passed.len() + 1 == live.len() {
        return Ok(if stack_waiting {
            RoundAdvance::ResolveStack
        } else {
            RoundAdvance::AdvanceStep
        });
    }
    Ok(RoundAdvance::GivePriority(live[(index + 1) % live.len()]))
}

pub fn announce_priority_pass(automatic: bool, unspent_mana: bool) -> bool {
    !automatic || unspent_mana
}
pub fn pass_round_complete(passes: usize, active_seats: usize) -> bool {
    passes >= active_seats
}

#[cfg(test)]
mod tests {
    use super::{
        activation_end_combat_step_permitted, offer_id_targets_concealed, type_line_has_land_type,
    };
    use std::collections::HashSet;

    #[test]
    fn type_line_land_detection_matches_python_type_parts() {
        for line in [
            "Land",
            "Basic Land — Forest",
            "Basic Snow Land – Plains",
            "Artifact Land - Seat of the Synod",
            "Creature Land — Forest Dryad",
            "Enchantment Land — Urza's Saga",
            "Instant // Basic Land — Island",
            "land",
        ] {
            assert!(type_line_has_land_type(line), "expected land for {line:?}");
        }
        for line in [
            "",
            "Creature — Landfall Elemental",
            "Instant — Land",
            "Sorcery — Mainland",
            "Artifact — Landmark",
            "Enchantment — Aura",
            "Legendary Creature — Human Wizard",
        ] {
            assert!(
                !type_line_has_land_type(line),
                "expected non-land for {line:?}"
            );
        }
    }

    #[test]
    fn concealed_offer_id_matching_handles_all_action_prefixes() {
        let concealed: HashSet<String> = ["obj-1", "ref-9"].into_iter().map(String::from).collect();
        for offer_id in [
            "activate:obj-1:ab1",
            "play-land:obj-1",
            "play-land:obj-1:face-0",
            "cast:ref-9",
            "cast-morph:ref-9",
            "cast-disguise:obj-1:extra",
        ] {
            assert!(
                offer_id_targets_concealed(offer_id, &concealed),
                "{offer_id}"
            );
        }
        for offer_id in [
            "",
            "pass",
            "concede",
            "activate:obj-2:ab1",
            "suspend:obj-1",
            "granted_special:discard:obj-1:a",
        ] {
            assert!(
                !offer_id_targets_concealed(offer_id, &concealed),
                "{offer_id}"
            );
        }
    }

    #[test]
    fn public_pool_survives_automatic_pass_and_skips_departed_seat() {
        use super::{PriorityFollowup, PriorityPassError, PriorityRound};
        let order = ["A", "B", "C"].map(String::from);
        let active = ["A", "C"].map(String::from);
        let mut round = PriorityRound::new(Some("A".into()), vec![]);
        let pool = [0, 1, 0, 0, 2, 0];
        let before = round.clone();
        assert_eq!(
            round.pass_with_mana("C", &order, &active, false, true, pool),
            Err(PriorityPassError::SeatDoesNotHavePriority)
        );
        assert_eq!(before, round);
        let pass = round
            .pass_with_mana("A", &order, &active, false, true, pool)
            .unwrap();
        assert_eq!(pass.followup, PriorityFollowup::GivePriority("C".into()));
        let event = pass.event.unwrap();
        assert_eq!(
            event.summary(),
            "A passed priority. Unspent mana: 1 U, 2 G."
        );
        assert_eq!(event.importance(), 1);
        let last = round
            .pass_with_mana("C", &order, &active, false, true, [0; 6])
            .unwrap();
        assert_eq!(last.followup, PriorityFollowup::AdvanceStep);
        assert!(last.event.is_none());
    }

    #[test]
    fn activation_window_accepts_only_the_current_end_combat_step() {
        assert!(activation_end_combat_step_permitted("combat", "end_combat"));
        for (phase, step) in [
            ("combat", "first_strike_damage"),
            ("combat", "combat_damage"),
            ("combat", "declare_blockers"),
            ("combat", "end_of_combat"),
            ("postcombat_main", "end_combat"),
            ("postcombat_main", "main"),
            ("ending", "end_step"),
        ] {
            assert!(!activation_end_combat_step_permitted(phase, step));
        }
    }
}
