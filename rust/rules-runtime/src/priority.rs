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

    fn snapshot(actor: &str, automatic: bool, mana: [u64; 6]) -> Option<Self> {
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
fn pass_round_complete(passes: usize, active_seats: usize) -> bool {
    passes >= active_seats
}

#[cfg(feature = "python")]
pub mod python {
    use super::{
        PriorityPassEvent, offer_id_targets_concealed, pass_round_complete, type_line_has_land_type,
    };
    use pyo3::types::{
        PyBool, PyDict, PyFloat, PyFrozenSet, PyInt, PyList, PyMapping, PySet, PyString, PyTuple,
        PyType,
    };
    use pyo3::{intern, prelude::*};
    use std::collections::HashSet;

    fn extract_concealed_set(concealed: &Bound<'_, PyAny>) -> PyResult<HashSet<String>> {
        let mut out = HashSet::new();
        for item in concealed.try_iter()? {
            let item = item?;
            if item.is_instance_of::<PyString>() {
                out.insert(item.extract::<String>()?);
            }
        }
        Ok(out)
    }

    fn mapping_get<'py>(
        row: &Bound<'py, PyAny>,
        key: &Bound<'py, PyString>,
    ) -> PyResult<Option<Bound<'py, PyAny>>> {
        if let Ok(dict) = row.cast_exact::<PyDict>() {
            return dict.get_item(key);
        }
        let value = row.call_method1(intern!(row.py(), "get"), (key,))?;
        if value.is_none() {
            Ok(None)
        } else {
            Ok(Some(value))
        }
    }

    fn row_uses_concealed_source(
        row: &Bound<'_, PyAny>,
        concealed: &HashSet<String>,
    ) -> PyResult<bool> {
        let py = row.py();
        if row.is_instance_of::<PyString>() {
            let text = row.cast::<PyString>()?.to_str()?;
            return Ok(concealed.contains(text));
        }
        if row.cast::<PyMapping>().is_err() {
            return Ok(false);
        }
        for field in [intern!(py, "card"), intern!(py, "source"), intern!(py, "s")] {
            if let Some(source) = mapping_get(row, field)? {
                if source.is_instance_of::<PyString>() {
                    let text = source.cast::<PyString>()?.to_str()?;
                    return Ok(concealed.contains(text));
                }
            }
        }
        let Some(raw_id) = mapping_get(row, intern!(py, "id"))? else {
            return Ok(false);
        };
        if !raw_id.is_truthy()? {
            return Ok(false);
        }
        let id_str = raw_id.str()?;
        Ok(offer_id_targets_concealed(id_str.to_str()?, concealed))
    }

    #[pyfunction]
    pub fn offer_uses_concealed_source(
        row: &Bound<'_, PyAny>,
        concealed: &Bound<'_, PyAny>,
    ) -> PyResult<bool> {
        let set = extract_concealed_set(concealed)?;
        row_uses_concealed_source(row, &set)
    }

    #[pyfunction]
    pub fn filter_concealed_offers<'py>(
        rows: &Bound<'py, PyAny>,
        concealed: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyList>> {
        let py = rows.py();
        let set = extract_concealed_set(concealed)?;
        let out = PyList::empty(py);
        for item in rows.try_iter()? {
            let row = item?;
            if !row_uses_concealed_source(&row, &set)? {
                out.append(row)?;
            }
        }
        Ok(out)
    }

    /// Gather ordered unique cast candidate `CardInstance` objects in a single Rust pass.
    #[pyfunction]
    pub fn priority_cast_candidate_objects<'py>(
        host: &Bound<'py, PyAny>,
        seat: &Bound<'py, PyAny>,
        candidate_permission: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyList>> {
        let py = host.py();
        let state = host.getattr(intern!(py, "state"))?;
        let players = state.getattr(intern!(py, "players"))?;
        let cards = state.getattr(intern!(py, "cards"))?;
        let player = players.get_item(seat)?;
        let zones = player.getattr(intern!(py, "zones"))?;

        let mut seen: HashSet<String> = HashSet::new();
        let result = PyList::empty(py);

        let push_if_new = |oid: &Bound<'py, PyAny>,
                           seen: &mut HashSet<String>,
                           result: &Bound<'py, PyList>|
         -> PyResult<()> {
            let key = oid.cast::<PyString>()?.to_str()?;
            if seen.insert(key.to_owned()) {
                result.append(cards.get_item(oid)?)?;
            }
            Ok(())
        };

        for zone_name in [intern!(py, "hand"), intern!(py, "command")] {
            for oid in zones.get_item(zone_name)?.try_iter()? {
                push_if_new(&oid?, &mut seen, &result)?;
            }
        }

        let library = zones.get_item(intern!(py, "library"))?;
        let lib_len = library.len()?;
        if lib_len > 0 {
            let top_oid = library.get_item(lib_len - 1)?;
            let top_key = top_oid.cast::<PyString>()?.to_str()?;
            if !seen.contains(top_key) {
                let top_card = cards.get_item(&top_oid)?;
                if candidate_permission
                    .call1((host, seat, &top_card))?
                    .is_truthy()?
                {
                    seen.insert(top_key.to_owned());
                    result.append(top_card)?;
                }
            }
        }

        let active_seats = host.getattr(intern!(py, "active_seats"))?;
        let owners = active_seats.try_iter()?.collect::<PyResult<Vec<_>>>()?;
        for zone_name in [intern!(py, "graveyard"), intern!(py, "exile")] {
            for owner in &owners {
                let owner_zones = players.get_item(owner)?.getattr(intern!(py, "zones"))?;
                for oid in owner_zones.get_item(zone_name)?.try_iter()? {
                    let oid = oid?;
                    let key = oid.cast::<PyString>()?.to_str()?;
                    if seen.contains(key) {
                        continue;
                    }
                    let card = cards.get_item(&oid)?;
                    if candidate_permission
                        .call1((host, seat, &card))?
                        .is_truthy()?
                    {
                        seen.insert(key.to_owned());
                        result.append(card)?;
                    }
                }
            }
        }
        Ok(result)
    }

    /// Return `true` iff `build_cast_offer` is mathematically guaranteed to return
    /// `CastProposalResult("unavailable", "land_not_spell")` (which `_cast_offers` drops).
    #[pyfunction]
    pub fn is_unmodified_plain_land_cast_skip(
        card: &Bound<'_, PyAny>,
        record: &Bound<'_, PyAny>,
        cast_method: &Bound<'_, PyAny>,
        face_name: &Bound<'_, PyAny>,
        cross_zone_type_possible: bool,
    ) -> PyResult<bool> {
        let py = card.py();
        if cross_zone_type_possible
            || !cast_method.is_none()
            || !face_name.is_none()
            || record.is_none()
        {
            return Ok(false);
        }
        let zone_obj = card.getattr(intern!(py, "zone"))?;
        let Ok(zone_str) = zone_obj.cast::<PyString>() else {
            return Ok(false);
        };
        let zone = zone_str.to_str()?;
        if zone != "hand" && zone != "command" {
            return Ok(false);
        }
        let kind_obj = card.getattr(intern!(py, "object_kind"))?;
        let Ok(kind_str) = kind_obj.cast::<PyString>() else {
            return Ok(false);
        };
        if kind_str.to_str()? != "card" {
            return Ok(false);
        }
        if card.getattr(intern!(py, "face_down"))?.is_truthy()?
            || card.getattr(intern!(py, "annotations"))?.is_truthy()?
            || record.getattr(intern!(py, "faces"))?.is_truthy()?
        {
            return Ok(false);
        }
        let type_line_obj = record.getattr(intern!(py, "type_line"))?;
        let Ok(type_line_str) = type_line_obj.cast::<PyString>() else {
            return Ok(false);
        };
        let type_line = type_line_str.to_str()?;
        if type_line.contains("//") {
            return Ok(false);
        }
        Ok(type_line_has_land_type(type_line))
    }

    /// Single-pass diagnostic partition and final catalog dict construction.
    #[pyfunction]
    #[allow(clippy::too_many_arguments)]
    pub fn assemble_priority_action_catalog<'py>(
        castable: &Bound<'py, PyAny>,
        lands: &Bound<'py, PyAny>,
        abilities: &Bound<'py, PyAny>,
        mana_abilities: &Bound<'py, PyAny>,
        special_actions: &Bound<'py, PyAny>,
        actions: &Bound<'py, PyAny>,
        cast_diagnostics: &Bound<'py, PyAny>,
        activation_diagnostics: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyDict>> {
        let py = castable.py();
        let unpayable = PyList::empty(py);
        let unresolved = PyList::empty(py);
        let status_key = intern!(py, "status");
        let unresolved_val = intern!(py, "unresolved");
        for source in [cast_diagnostics, activation_diagnostics] {
            for item in source.try_iter()? {
                let row = item?;
                if row.get_item(status_key)?.eq(unresolved_val)? {
                    unresolved.append(row)?;
                } else {
                    unpayable.append(row)?;
                }
            }
        }
        let diagnostic = PyDict::new(py);
        diagnostic.set_item(intern!(py, "unpayable"), unpayable)?;
        diagnostic.set_item(intern!(py, "unresolved_cost_semantics"), unresolved)?;
        let out = PyDict::new(py);
        out.set_item(intern!(py, "cast"), castable)?;
        out.set_item(intern!(py, "lands"), lands)?;
        out.set_item(intern!(py, "abilities"), abilities)?;
        out.set_item(intern!(py, "mana_abilities"), mana_abilities)?;
        out.set_item(intern!(py, "special_actions"), special_actions)?;
        out.set_item(intern!(py, "actions"), actions)?;
        out.set_item(intern!(py, "diagnostic"), diagnostic)?;
        Ok(out)
    }

    /// Recursively clone plain JSON-shaped catalog values; return `None` if any
    /// nested value is not an exact builtin immutable scalar or plain container.
    #[pyfunction]
    pub fn clone_priority_catalog_value<'py>(
        value: &Bound<'py, PyAny>,
    ) -> PyResult<Option<Bound<'py, PyAny>>> {
        let py = value.py();
        if value.is_none()
            || value.is_exact_instance_of::<PyBool>()
            || value.is_exact_instance_of::<PyInt>()
            || value.is_exact_instance_of::<PyFloat>()
            || value.is_exact_instance_of::<PyString>()
            || value.is_exact_instance_of::<PyFrozenSet>()
        {
            return Ok(Some(value.clone()));
        }
        if let Ok(dict) = value.cast_exact::<PyDict>() {
            let out = PyDict::new(py);
            for (k, v) in dict.iter() {
                let Some(ck) = clone_priority_catalog_value(&k)? else {
                    return Ok(None);
                };
                let Some(cv) = clone_priority_catalog_value(&v)? else {
                    return Ok(None);
                };
                out.set_item(ck, cv)?;
            }
            return Ok(Some(out.into_any()));
        }
        if let Ok(list) = value.cast_exact::<PyList>() {
            let out = PyList::empty(py);
            for item in list.iter() {
                let Some(cloned) = clone_priority_catalog_value(&item)? else {
                    return Ok(None);
                };
                out.append(cloned)?;
            }
            return Ok(Some(out.into_any()));
        }
        if let Ok(tuple) = value.cast_exact::<PyTuple>() {
            let mut items = Vec::with_capacity(tuple.len());
            for item in tuple.iter() {
                let Some(cloned) = clone_priority_catalog_value(&item)? else {
                    return Ok(None);
                };
                items.push(cloned);
            }
            return Ok(Some(PyTuple::new(py, items)?.into_any()));
        }
        if let Ok(set) = value.cast_exact::<PySet>() {
            let out = PySet::empty(py)?;
            for item in set.iter() {
                let Some(cloned) = clone_priority_catalog_value(&item)? else {
                    return Ok(None);
                };
                out.add(cloned)?;
            }
            return Ok(Some(out.into_any()));
        }
        Ok(None)
    }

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
