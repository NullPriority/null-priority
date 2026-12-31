pub(crate) mod python {
    use _np_rules_native::priority::{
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
        for (count, symbol) in mana.iter_mut().zip(_np_rules_native::mana_search::COLORS) {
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
