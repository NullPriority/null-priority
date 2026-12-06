//! Merge the current Oracle candidates into the compiled fragment read.

use crate::python_oracle_selection::{
    scoped_candidates, select_oracle_programs, visit_oracle_matches,
};
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySet, PyString, PyTuple};

#[pyfunction]
pub fn stock_static_catalog_is_empty<'py>(
    semantics: &Bound<'py, PyAny>,
    oracle_id: &Bound<'py, PyAny>,
    card: &Bound<'py, PyAny>,
    handler_zones: &Bound<'py, PySet>,
    ability_zones: &Bound<'py, PySet>,
    coverage_marker: &Bound<'py, PyString>,
    arrival_event: &Bound<'py, PyString>,
    stock: &Bound<'py, PyTuple>,
) -> PyResult<bool> {
    let py = semantics.py();
    let reader = semantics.getattr(intern!(py, "programs_for_oracle"))?;
    if !is_stock_reader(&reader, semantics, stock)? {
        return Ok(false);
    }
    let reader = semantics.getattr(intern!(py, "_oracle_candidates"))?;
    let Some(candidates) = borrow_static_oracle_candidates(semantics, oracle_id, stock, &reader)?
    else {
        return Ok(false);
    };
    let Ok(candidates) = candidates.cast_exact::<PyTuple>() else {
        return Ok(false);
    };
    let program_type = stock.get_item(7)?;
    for program in candidates.iter() {
        if !program.get_type().is(&program_type) {
            return Ok(false);
        }
        if !program.getattr(intern!(py, "oracle_id"))?.eq(oracle_id)? {
            continue;
        }
        let event = program.getattr(intern!(py, "event"))?;
        if event.eq(intern!(py, "activate"))?
            || event.eq(intern!(py, "characteristics.evaluate"))?
            || supplies_static_fragment(
                &program,
                card,
                handler_zones,
                ability_zones,
                coverage_marker,
                arrival_event,
            )?
        {
            return Ok(false);
        }
    }
    Ok(true)
}

#[pyfunction]
#[pyo3(signature = (
    programs, programs_by_key, card, handler_zones, ability_zones, coverage_marker, arrival_event, oracle_id=None
))]
pub fn merge_compiled_fragment_programs<'py>(
    programs: &Bound<'py, PyAny>,
    programs_by_key: &Bound<'py, PyDict>,
    card: &Bound<'py, PyAny>,
    handler_zones: &Bound<'py, PySet>,
    ability_zones: &Bound<'py, PySet>,
    coverage_marker: &Bound<'py, PyString>,
    arrival_event: &Bound<'py, PyString>,
    oracle_id: Option<&Bound<'py, PyAny>>,
) -> PyResult<()> {
    merge_candidates(
        programs,
        Some(programs_by_key.clone()),
        card,
        handler_zones,
        ability_zones,
        coverage_marker,
        arrival_event,
        oracle_id,
    )?;
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (
    semantics, oracle_id, card, handler_zones, ability_zones, coverage_marker, arrival_event,
    stock, programs_by_key=None
))]
pub fn merge_current_static_oracle_programs<'py>(
    semantics: &Bound<'py, PyAny>,
    oracle_id: &Bound<'py, PyAny>,
    card: &Bound<'py, PyAny>,
    handler_zones: &Bound<'py, PySet>,
    ability_zones: &Bound<'py, PySet>,
    coverage_marker: &Bound<'py, PyString>,
    arrival_event: &Bound<'py, PyString>,
    stock: &Bound<'py, PyTuple>,
    programs_by_key: Option<Bound<'py, PyDict>>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let py = semantics.py();
    let reader = semantics.getattr(intern!(py, "programs_for_oracle"))?;
    let borrowed = is_stock_reader(&reader, semantics, stock)?;
    let candidates = if borrowed {
        read_static_oracle_candidates(semantics, oracle_id, stock)?
    } else {
        reader.call1((oracle_id,))?
    };
    if candidates
        .cast_exact::<PyTuple>()
        .is_ok_and(|rows| rows.is_empty())
        || candidates
            .cast_exact::<PyList>()
            .is_ok_and(|rows| rows.is_empty())
    {
        return Ok(programs_by_key);
    }
    merge_candidates(
        &candidates,
        programs_by_key,
        card,
        handler_zones,
        ability_zones,
        coverage_marker,
        arrival_event,
        borrowed.then_some(oracle_id),
    )
}

fn read_static_oracle_candidates<'py>(
    semantics: &Bound<'py, PyAny>,
    oracle_id: &Bound<'py, PyAny>,
    stock: &Bound<'py, PyTuple>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = semantics.py();
    let read = semantics.getattr(intern!(py, "_oracle_candidates"))?;
    match borrow_static_oracle_candidates(semantics, oracle_id, stock, &read)? {
        Some(candidates) => Ok(candidates),
        None => read.call1((oracle_id,)),
    }
}

fn borrow_static_oracle_candidates<'py>(
    semantics: &Bound<'py, PyAny>,
    oracle_id: &Bound<'py, PyAny>,
    stock: &Bound<'py, PyTuple>,
    read: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let py = semantics.py();
    if let Ok(layout) = stock.get_item(6) {
        let layout = layout.cast_into::<PyTuple>()?;
        let kind = semantics.get_type();
        // The caller already proved the exact registry type. Read its class
        // table so a custom instance getter stays on the original path.
        let dictionary = kind.getattr(intern!(py, "__dict__"))?;
        if !dictionary.contains(intern!(py, "__getattribute__"))?
            && kind
                .getattr(intern!(py, "__base__"))?
                .is(&py.get_type::<PyAny>())
            && matching_bound_function(
                read,
                semantics,
                &stock.get_item(1)?,
                &layout.get_item(0)?,
                &layout.get_item(1)?,
            )?
            .is_some()
        {
            return scoped_candidates(
                semantics,
                oracle_id,
                &layout.get_item(2)?.cast_into::<PyTuple>()?,
            )
            .map(Some);
        }
    }
    Ok(None)
}

fn matching_bound_function<'py>(
    reader: &Bound<'py, PyAny>,
    receiver: &Bound<'py, PyAny>,
    method_type: &Bound<'py, PyAny>,
    expected: &Bound<'py, PyAny>,
    code: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let py = reader.py();
    if !reader.get_type().is(method_type) || !reader.getattr(intern!(py, "__self__"))?.is(receiver)
    {
        return Ok(None);
    }
    let function = reader.getattr(intern!(py, "__func__"))?;
    if function.is(expected) && function.getattr(intern!(py, "__code__"))?.is(code) {
        Ok(Some(function))
    } else {
        Ok(None)
    }
}

fn is_stock_reader<'py>(
    reader: &Bound<'py, PyAny>,
    semantics: &Bound<'py, PyAny>,
    stock: &Bound<'py, PyTuple>,
) -> PyResult<bool> {
    let py = reader.py();
    if !semantics.get_type().is(&stock.get_item(0)?) {
        return Ok(false);
    }
    let Some(function) = matching_bound_function(
        reader,
        semantics,
        &stock.get_item(1)?,
        &stock.get_item(2)?,
        &stock.get_item(3)?,
    )?
    else {
        return Ok(false);
    };
    let globals = function
        .getattr(intern!(py, "__globals__"))?
        .cast_into_exact::<PyDict>()?;
    let native = stock.get_item(4)?;
    if !globals
        .get_item(intern!(py, "_native"))?
        .is_some_and(|active| active.is(&native))
    {
        return Ok(false);
    }
    Ok(native
        .getattr(intern!(py, "select_oracle_programs"))?
        .is(&stock.get_item(5)?))
}

fn merge_candidates<'py>(
    programs: &Bound<'py, PyAny>,
    mut programs_by_key: Option<Bound<'py, PyDict>>,
    card: &Bound<'py, PyAny>,
    handler_zones: &Bound<'py, PySet>,
    ability_zones: &Bound<'py, PySet>,
    coverage_marker: &Bound<'py, PyString>,
    arrival_event: &Bound<'py, PyString>,
    oracle_id: Option<&Bound<'py, PyAny>>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let merge = |program| {
        merge_program(
            program,
            &mut programs_by_key,
            card,
            handler_zones,
            ability_zones,
            coverage_marker,
            arrival_event,
        )
    };
    let selected;
    let programs = if let Some(oracle_id) = oracle_id {
        if let Ok(candidates) = programs.cast_exact::<PyTuple>() {
            // Observe all Oracle reads before eligibility can run Python.
            let mut matches = Vec::new();
            visit_oracle_matches(
                candidates.iter().map(Ok),
                oracle_id,
                None,
                None,
                false,
                |program| {
                    matches.push(program);
                    Ok(())
                },
            )?;
            matches.iter().cloned().try_for_each(merge)?;
            return Ok(programs_by_key);
        }
        selected = select_oracle_programs(programs, oracle_id, None, None, None)?;
        selected.as_any()
    } else {
        // An overridden reader may return a streaming iterator. Keep its
        // iteration interleaved with key and eligibility reads.
        programs
    };
    let mut merge = merge;
    programs
        .try_iter()?
        .try_for_each(|program| merge(program?))?;
    Ok(programs_by_key)
}

fn merge_program<'py>(
    program: Bound<'py, PyAny>,
    programs_by_key: &mut Option<Bound<'py, PyDict>>,
    card: &Bound<'py, PyAny>,
    handler_zones: &Bound<'py, PySet>,
    ability_zones: &Bound<'py, PySet>,
    coverage_marker: &Bound<'py, PyString>,
    arrival_event: &Bound<'py, PyString>,
) -> PyResult<()> {
    if supplies_static_fragment(
        &program,
        card,
        handler_zones,
        ability_zones,
        coverage_marker,
        arrival_event,
    )? {
        let py = card.py();
        // Current candidates shadow legacy entries before the typed
        // emitter checks trust, the selected face and granted-only flags.
        let key = program.getattr(intern!(py, "key"))?;
        programs_by_key
            .get_or_insert_with(|| PyDict::new(py))
            .set_item(key, program)?;
    }
    Ok(())
}

fn supplies_static_fragment<'py>(
    program: &Bound<'py, PyAny>,
    card: &Bound<'py, PyAny>,
    handler_zones: &Bound<'py, PySet>,
    ability_zones: &Bound<'py, PySet>,
    coverage_marker: &Bound<'py, PyString>,
    arrival_event: &Bound<'py, PyString>,
) -> PyResult<bool> {
    let py = card.py();
    let card_zone = card.getattr(intern!(py, "zone"))?;
    let copiable_zone = match card_zone
        .cast_exact::<PyString>()
        .ok()
        .and_then(|zone| zone.to_str().ok())
    {
        Some(zone) => matches!(zone, "battlefield" | "stack"),
        None => PySet::new(py, ["battlefield", "stack"])?.contains(card_zone)?,
    };
    let copiable_arrival = copiable_zone
        && program
            .getattr(intern!(py, "active_zone"))?
            .eq(intern!(py, "graveyard"))?
        && program.getattr(intern!(py, "event"))?.eq(arrival_event)?;
    // Copies retain the printed departure observer through arrival, before token cleanup.
    let handler = handler_zones.contains(program.getattr(intern!(py, "active_zone"))?)?
        && program.getattr(intern!(py, "handlers"))?.is_truthy()?;
    Ok(handler
        || ((ability_zones.contains(program.getattr(intern!(py, "active_zone"))?)?
            || copiable_arrival)
            && program
                .getattr(intern!(py, "coverage"))?
                .contains(coverage_marker)?))
}

/// Prepare the two ability-source scopes from the live card in one native read.
#[pyfunction]
pub fn compiled_fragment_scopes<'py>(
    card: &Bound<'py, PyAny>,
    public_zones: &Bound<'py, PyAny>,
    discard_zone: &Bound<'py, PyAny>,
) -> PyResult<(Bound<'py, PySet>, Bound<'py, PySet>)> {
    let py = card.py();
    let zone = intern!(py, "zone");
    let handlers = PySet::new(py, ["battlefield", "all"])?;
    let abilities = PySet::new(py, ["battlefield", "all"])?;
    let current = card.getattr(zone)?;
    let in_extra_zone = match current
        .cast_exact::<PyString>()
        .ok()
        .and_then(|name| name.to_str().ok())
    {
        Some(text) => matches!(text, "graveyard" | "stack"),
        None => PySet::new(py, ["graveyard", "stack"])?.contains(current)?,
    };
    if in_extra_zone {
        abilities.add(card.getattr(zone)?)?;
    }
    if public_zones.contains(card.getattr(zone)?)?
        && !card.getattr(intern!(py, "face_down"))?.is_truthy()?
    {
        abilities.add(discard_zone)?;
    }
    Ok((handlers, abilities))
}
