//! Merge the current Oracle candidates into the compiled fragment read.

use crate::python_oracle_selection::{select_oracle_programs, visit_oracle_matches};
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PySet, PyString, PyTuple};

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
    let merge = |program| {
        merge_program(
            program,
            programs_by_key,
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
            return matches.iter().cloned().try_for_each(merge);
        }
        selected = select_oracle_programs(programs, oracle_id, None, None, None)?;
        selected.as_any()
    } else {
        // An overridden reader may return a streaming iterator. Keep its
        // iteration interleaved with key and eligibility reads.
        programs
    };
    programs.try_iter()?.try_for_each(|program| merge(program?))
}

fn merge_program<'py>(
    program: Bound<'py, PyAny>,
    programs_by_key: &Bound<'py, PyDict>,
    card: &Bound<'py, PyAny>,
    handler_zones: &Bound<'py, PySet>,
    ability_zones: &Bound<'py, PySet>,
    coverage_marker: &Bound<'py, PyString>,
    arrival_event: &Bound<'py, PyString>,
) -> PyResult<()> {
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
    if handler
        || ((ability_zones.contains(program.getattr(intern!(py, "active_zone"))?)?
            || copiable_arrival)
            && program
                .getattr(intern!(py, "coverage"))?
                .contains(coverage_marker)?)
    {
        // Current candidates shadow legacy entries before the typed
        // emitter checks trust, the selected face and granted-only flags.
        programs_by_key.set_item(program.getattr(intern!(py, "key"))?, program)?;
    }
    Ok(())
}
