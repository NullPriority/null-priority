use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySet, PyString, PyTuple};

#[pyfunction]
pub fn prepare_oracle_program_groups<'py>(
    programs: &Bound<'py, PyDict>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let py = programs.py();
    let buckets = PyDict::new(py);
    // Capture insertion order before reading any user-owned program attributes.
    for program in programs.values().iter() {
        let oracle_id = program.getattr(intern!(py, "oracle_id"))?;
        if oracle_id.is_none() {
            continue;
        }
        if !oracle_id.is_exact_instance_of::<PyString>() {
            return Ok(None);
        }
        if let Some(bucket) = buckets.get_item(&oracle_id)? {
            bucket.cast_into::<PyList>()?.append(program)?;
        } else {
            buckets.set_item(oracle_id, PyList::new(py, [program])?)?;
        }
    }
    let result = PyDict::new(py);
    for (key, programs) in buckets.iter() {
        result.set_item(key, programs.cast_into::<PyList>()?.to_tuple())?;
    }
    Ok(Some(result))
}

#[pyfunction]
#[pyo3(signature = (programs, oracle_id, active_zone=None, event=None, handler_key=None))]
pub fn select_oracle_programs<'py>(
    programs: &Bound<'py, PyAny>,
    oracle_id: &Bound<'py, PyAny>,
    active_zone: Option<&Bound<'py, PyAny>>,
    event: Option<&Bound<'py, PyAny>>,
    handler_key: Option<&Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyList>> {
    let py = programs.py();
    let selected = PyList::empty(py);
    if let Ok(tuple) = programs.cast_exact::<PyTuple>() {
        append_oracle_matches(
            tuple.iter().map(Ok),
            &selected,
            oracle_id,
            active_zone,
            event,
            handler_key.is_some(),
        )?;
    } else {
        append_oracle_matches(
            programs.try_iter()?,
            &selected,
            oracle_id,
            active_zone,
            event,
            handler_key.is_some(),
        )?;
    }
    if let Some(handler_key) = handler_key.filter(|_| !selected.is_empty()) {
        if selected.len() == 1 {
            handler_key.call1((selected.get_item(0)?,))?;
            return Ok(selected);
        }
        let options = PyDict::new(py);
        options.set_item(intern!(py, "key"), handler_key)?;
        selected.call_method(intern!(py, "sort"), (), Some(&options))?;
    }
    Ok(selected)
}

fn append_oracle_matches<'py>(
    programs: impl Iterator<Item = PyResult<Bound<'py, PyAny>>>,
    selected: &Bound<'py, PyList>,
    oracle_id: &Bound<'py, PyAny>,
    active_zone: Option<&Bound<'py, PyAny>>,
    event: Option<&Bound<'py, PyAny>>,
    require_handlers: bool,
) -> PyResult<()> {
    let py = selected.py();
    for program in programs {
        let program = program?;
        if !program.getattr(intern!(py, "oracle_id"))?.eq(oracle_id)? {
            continue;
        }
        if let Some(active_zone) = active_zone {
            if !program
                .getattr(intern!(py, "active_zone"))?
                .eq(active_zone)?
            {
                continue;
            }
        }
        if let Some(event) = event {
            if !program.getattr(intern!(py, "event"))?.eq(event)? {
                continue;
            }
        }
        if require_handlers && !program.getattr(intern!(py, "handlers"))?.is_truthy()? {
            continue;
        }
        selected.append(program)?;
    }
    Ok(())
}

fn compatibility_programs<'py>(
    semantics: &Bound<'py, PyAny>,
    source: &Bound<'py, PyAny>,
    resolve_oracle: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = semantics.py();
    let selection = PyDict::new(py);
    selection.set_item(intern!(py, "active_zone"), "battlefield")?;
    selection.set_item(intern!(py, "event"), "characteristics.evaluate")?;
    let oracle_id = resolve_oracle.call1((source,))?;
    let handlers = semantics.call_method(
        intern!(py, "runtime_handler_programs_for_oracle"),
        (oracle_id,),
        Some(&selection),
    )?;
    let programs = PyDict::new(py);
    for handler in handlers.try_iter()? {
        let handler = handler?;
        programs.set_item(handler.getattr(intern!(py, "key"))?, handler)?;
    }
    Ok(programs)
}

#[pyfunction]
pub fn select_applicable_static_programs<'py>(
    semantics: &Bound<'py, PyAny>,
    source: &Bound<'py, PyAny>,
    semantic_keys: &Bound<'py, PyAny>,
    resolve_oracle: &Bound<'py, PyAny>,
    eager_compatibility: bool,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = semantics.py();
    let keys = PySet::empty(py)?;
    for key in semantic_keys.try_iter()? {
        let key = key?;
        if key.is_exact_instance_of::<PyString>() && key.is_truthy()? {
            keys.add(key)?;
        }
    }
    if keys.is_empty() {
        return Ok(PyTuple::empty(py));
    }
    let keys = PyList::new(py, keys.iter())?;
    keys.sort()?;
    let mut compatibility = if eager_compatibility {
        Some(compatibility_programs(semantics, source, resolve_oracle)?)
    } else {
        None
    };
    let mut programs = Vec::new();
    for key in keys.iter() {
        let direct = semantics.call_method1(intern!(py, "get"), (&key,))?;
        let candidate = if direct.is_truthy()? {
            direct
        } else {
            if compatibility.is_none() {
                compatibility = Some(compatibility_programs(semantics, source, resolve_oracle)?);
            }
            let Some(candidate) = compatibility
                .as_ref()
                .expect("prepared compatibility map")
                .get_item(key)?
            else {
                continue;
            };
            candidate
        };
        if !candidate.is_none()
            && candidate.getattr(intern!(py, "handlers"))?.is_truthy()?
            && candidate
                .getattr(intern!(py, "active_zone"))?
                .eq(intern!(py, "battlefield"))?
            && candidate
                .getattr(intern!(py, "event"))?
                .eq(intern!(py, "characteristics.evaluate"))?
            && candidate
                .getattr(intern!(py, "ability_id"))?
                .call_method1(intern!(py, "startswith"), ("static:",))?
                .is_truthy()?
        {
            programs.push(candidate);
        }
    }
    PyTuple::new(py, programs)
}
