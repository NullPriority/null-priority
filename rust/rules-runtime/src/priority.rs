//! Priority passing and the end of a consecutive pass round (CR 117.3d, 117.4).

/// The end-of-combat activation window is independent of who controls the source.
pub fn activation_end_combat_step_permitted(phase: &str, step: &str) -> bool {
    matches!((phase, step), ("combat", "end_combat"))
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
}

impl PriorityPassEvent {
    pub const CODE: &str = "priority.pass";
    pub const IMPORTANCE: u8 = 0;

    pub fn summary(&self) -> String {
        format!("{} passed priority.", self.seat)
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

        let followup = if self.passes.len() + 1 >= active_seats.len() {
            if stack_waiting {
                PriorityFollowup::ResolveStack
            } else {
                PriorityFollowup::AdvanceStep
            }
        } else {
            let next = next_active_after(actor, turn_order, active_seats);
            if next.is_empty() {
                return Err(PriorityPassError::InvalidSeat);
            }
            PriorityFollowup::GivePriority(next.to_owned())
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
        let event = (!automatic).then(|| PriorityPassEvent {
            seat: actor.to_owned(),
        });
        Ok(PriorityTransition { followup, event })
    }
}

fn next_active_after<'a>(
    seat: &str,
    turn_order: &'a [String],
    active_seats: &'a [String],
) -> &'a str {
    if let Some(index) = turn_order.iter().position(|candidate| candidate == seat) {
        let (before, after) = turn_order.split_at(index + 1);
        if let Some(candidate) = after
            .iter()
            .chain(before)
            .find(|candidate| active_seats.contains(candidate))
        {
            return candidate;
        }
    }
    // An incomplete pass round always has at least two active seats.
    &active_seats[0]
}

#[cfg(test)]
mod tests {
    use super::activation_end_combat_step_permitted;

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
