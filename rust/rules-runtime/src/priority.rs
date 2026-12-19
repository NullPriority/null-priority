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
    /// WUBRGC counts only. Never capture source objects or payment restrictions.
    pub mana: [u64; 6],
}

impl PriorityPassEvent {
    pub const CODE: &str = "priority.pass";
    pub const IMPORTANCE: u8 = 0;

    fn snapshot(actor: &str, automatic: bool, mana: [u64; 6]) -> Option<Self> {
        (!automatic || mana != [0; 6]).then(|| Self {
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

        let followup = if pass_round_complete(self.passes.len() + 1, active_seats.len()) {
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
        let event = PriorityPassEvent::snapshot(actor, automatic, mana);
        Ok(PriorityTransition { followup, event })
    }
}

fn pass_round_complete(passes: usize, active_seats: usize) -> bool {
    passes >= active_seats
}

#[cfg(feature = "python")]
pub mod python {
    use super::{PriorityPassEvent, pass_round_complete};
    use pyo3::types::{PyDict, PyList, PySet, PyTuple, PyType};
    use pyo3::{intern, prelude::*};

    #[pyfunction]
    pub fn prepare_priority_pass<'py>(
        host: &Bound<'py, PyAny>,
        state: &Bound<'py, PyAny>,
        seat: &Bound<'py, PyAny>,
        duplicate_error: &Bound<'py, PyType>,
        plan: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = state.py();
        let mut passes = state
            .getattr(intern!(py, "priority_passes"))?
            .try_iter()?
            .collect::<PyResult<Vec<_>>>()?;
        passes.push(seat.clone());
        let passes = PyTuple::new(py, passes)?;
        if PySet::new(py, passes.iter())?.len() != passes.len() {
            return Err(PyErr::from_type(
                duplicate_error.clone(),
                "A priority round contains duplicate seats",
            ));
        }
        let complete = pass_round_complete(
            passes.len(),
            host.getattr(intern!(py, "active_seats"))?.len()?,
        );
        let next = if complete {
            py.None().into_bound(py)
        } else {
            host.call_method1(intern!(py, "_next_active_after"), (seat,))?
        };
        let options = PyDict::new(py);
        options.set_item("seat", seat)?;
        options.set_item("passes", passes)?;
        options.set_item("next_seat", next)?;
        options.set_item("round_complete", complete)?;
        options.set_item(
            "stack_waiting",
            state.getattr(intern!(py, "stack"))?.is_truthy()?,
        )?;
        plan.call((), Some(&options))
    }

    /// Commit the ordered effects of an admitted pass. The engine command
    /// transaction already holds the state and both journal rollback points.
    #[pyfunction]
    pub fn commit_priority_pass(
        host: &Bound<'_, PyAny>,
        state: &Bound<'_, PyAny>,
        plan: &Bound<'_, PyAny>,
        automatic: &Bound<'_, PyAny>,
        stale_error: &Bound<'_, PyType>,
    ) -> PyResult<()> {
        let py = state.py();
        let seat = plan.getattr(intern!(py, "seat"))?;
        let player_name = intern!(py, "priority_player");
        let passes_name = intern!(py, "priority_passes");
        if state.getattr(player_name)?.ne(&seat)? {
            return Err(PyErr::from_type(
                stale_error.clone(),
                "Priority pass plan is stale",
            ));
        }
        let passes = plan.getattr(intern!(py, "passes"))?;
        let passes = PyList::new(py, passes.try_iter()?.collect::<PyResult<Vec<_>>>()?)?;
        let pool = state
            .getattr(intern!(py, "players"))?
            .get_item(&seat)?
            .getattr(intern!(py, "mana_pool"))?;
        let mut mana = [0_u64; 6];
        for (count, symbol) in mana.iter_mut().zip(crate::mana_search::COLORS) {
            *count = pool
                .call_method1(intern!(py, "get"), (symbol, 0))?
                .extract()?;
        }
        let actor = seat.extract::<String>()?;
        let event = PriorityPassEvent::snapshot(&actor, automatic.is_truthy()?, mana);
        state.setattr(passes_name, passes)?;
        if let Some(event) = event {
            let options = PyDict::new(py);
            options.set_item("importance", event.importance())?;
            host.call_method(
                intern!(py, "_log"),
                (&seat, PriorityPassEvent::CODE, event.summary()),
                Some(&options),
            )?;
        }
        let live_state = host.getattr(intern!(py, "state"))?;
        if !plan.getattr(intern!(py, "round_complete"))?.is_truthy()? {
            return live_state.setattr(player_name, plan.getattr(intern!(py, "next_seat"))?);
        }
        live_state.setattr(player_name, py.None())?;
        live_state.setattr(passes_name, PyList::empty(py))?;
        if plan.getattr(intern!(py, "stack_waiting"))?.is_truthy()? {
            host.call_method0(intern!(py, "_prepare_stack_resolution"))?;
        } else {
            host.call_method0(intern!(py, "_advance_step"))?;
        }
        Ok(())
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
