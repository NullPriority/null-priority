#![allow(unsafe_code)] // Audited Phase 5.1 FFI boundary inside np-python; keep np-rules-native safe.
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyDict, PyList, PySet, PyString, PyTuple, PyType};
use pyo3::{exceptions::PyAttributeError, ffi, intern};
use std::ptr;

use crate::python_static_presence::is_static_program;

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

/// Build one Oracle bucket while retaining registry order and live reads
/// of program descriptors. The enclosing pin owns the bucket's lifetime.
#[pyfunction]
pub fn prepare_oracle_program_bucket<'py>(
    programs: &Bound<'py, PyAny>,
    oracle_id: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = programs.py();
    let mut candidates = Vec::new();
    visit_oracle_matches(
        programs.call_method0(intern!(py, "values"))?.try_iter()?,
        oracle_id,
        None,
        None,
        false,
        |program| {
            candidates.push(program);
            Ok(())
        },
    )?;
    PyTuple::new(py, candidates)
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
    let append = |program| selected.append(program);
    if let Ok(tuple) = programs.cast_exact::<PyTuple>() {
        visit_oracle_matches(
            tuple.iter().map(Ok),
            oracle_id,
            active_zone,
            event,
            handler_key.is_some(),
            append,
        )?;
    } else {
        visit_oracle_matches(
            programs.try_iter()?,
            oracle_id,
            active_zone,
            event,
            handler_key.is_some(),
            append,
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

#[pyfunction]
#[pyo3(signature = (registry, oracle_id, active_zone, event, handler_key, readers, runtime_selector=None))]
pub fn select_scoped_oracle_programs<'py>(
    registry: &Bound<'py, PyAny>,
    oracle_id: &Bound<'py, PyAny>,
    active_zone: Option<&Bound<'py, PyAny>>,
    event: Option<&Bound<'py, PyAny>>,
    handler_key: Option<&Bound<'py, PyAny>>,
    readers: &Bound<'py, PyTuple>,
    runtime_selector: Option<&Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let candidates = scoped_candidates(registry, oracle_id, readers)?;
    let py = registry.py();
    if let Some(native) = runtime_selector {
        if candidates
            .cast_exact::<PyTuple>()
            .is_ok_and(|rows| rows.is_empty())
        {
            return Ok(PyList::empty(py).into_any());
        }
        // Runtime handlers resolve the selector after the candidate read.
        // In particular, the cold preparation hook can replace that owner.
        let select = native.getattr(intern!(py, "select_oracle_programs"))?;
        if !select.is(&readers.get_item(3)?) {
            return select.call1((candidates, oracle_id, active_zone, event, handler_key));
        }
    }
    Ok(select_oracle_programs(&candidates, oracle_id, active_zone, event, handler_key)?.into_any())
}

fn context_value<'py>(reader: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    static CONTEXT_VAR_TYPE: PyOnceLock<Py<PyType>> = PyOnceLock::new();
    let py = reader.py();
    let context_var = CONTEXT_VAR_TYPE.get_or_try_init(py, || {
        // SAFETY: The constructor takes a NUL-terminated name and returns
        // an owned reference or raises a Python exception.
        let witness = unsafe {
            Bound::from_owned_ptr_or_err(
                py,
                ffi::PyContextVar_New(c"quorune_oracle_context".as_ptr(), ptr::null_mut()),
            )
        }?;
        Ok::<_, PyErr>(witness.get_type().unbind())
    })?;
    if reader.get_type_ptr().cast::<ffi::PyObject>() == context_var.as_ptr() {
        let mut value = ptr::null_mut();
        // SAFETY: The reader is a ContextVar. An unset variable without a
        // default falls through to get() so it keeps its LookupError.
        if unsafe { ffi::PyContextVar_Get(reader.as_ptr(), ptr::null_mut(), &mut value) } < 0 {
            return Err(PyErr::fetch(py));
        }
        if !value.is_null() {
            // SAFETY: PyContextVar_Get returns a new reference here.
            return Ok(unsafe { Bound::from_owned_ptr(py, value) });
        }
    }
    reader.call_method0(intern!(py, "get"))
}

pub(crate) fn scoped_candidates<'py>(
    registry: &Bound<'py, PyAny>,
    oracle_id: &Bound<'py, PyAny>,
    readers: &Bound<'py, PyTuple>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = registry.py();
    let programs = intern!(py, "_programs");
    let values = || {
        registry
            .getattr(programs)?
            .call_method0(intern!(py, "values"))
    };
    if !oracle_id.is_exact_instance_of::<PyString>() {
        return values();
    }
    let batch = context_value(&readers.get_item(1)?)?;
    let mut grouping_batch = py.None().into_bound(py);
    let (cache, identity) =
        if !batch.is_none() && batch.getattr(intern!(py, "registry"))?.is(registry) {
            let cache = batch
                .getattr(intern!(py, "oracle_programs"))?
                .cast_into::<PyDict>()?;
            let identity = registry.getattr(intern!(py, "_oracle_lookup_identity"))?;
            if registry.getattr(programs)?.is_exact_instance_of::<PyDict>() {
                let groups = batch
                    .getattr(intern!(py, "oracle_groups"))?
                    .cast_into::<PyDict>()?;
                match groups.get_item(&identity)? {
                    Some(groups) if !groups.is_none() => {
                        let empty = PyTuple::empty(py);
                        let candidates = if let Ok(groups) = groups.cast_exact::<PyDict>() {
                            groups
                                .get_item(oracle_id)?
                                .unwrap_or_else(|| empty.into_any())
                        } else {
                            groups.call_method1(intern!(py, "get"), (oracle_id, empty))?
                        };
                        return if candidates.is_none() {
                            values()
                        } else {
                            Ok(candidates)
                        };
                    }
                    None => grouping_batch = batch,
                    Some(_) => (),
                }
            }
            (cache, identity)
        } else {
            let frame = context_value(&readers.get_item(0)?)?;
            if frame.is_none() {
                return values();
            }
            let host = frame.getattr(intern!(py, "host"))?;
            match host.getattr(intern!(py, "semantics")) {
                Ok(semantics) if semantics.is(registry) => (),
                Err(error) if !error.is_instance_of::<PyAttributeError>(py) => return Err(error),
                _ => return values(),
            }
            let field = intern!(py, "oracle_programs");
            let cache = frame.getattr(field)?;
            let cache = if cache.is_none() {
                let cache = PyDict::new(py);
                frame.setattr(field, &cache)?;
                cache
            } else {
                cache.cast_into::<PyDict>()?
            };
            (
                cache,
                registry.getattr(intern!(py, "_oracle_lookup_identity"))?,
            )
        };
    let key = PyTuple::new(py, [identity, oracle_id.clone()])?;
    if let Some(candidates) = cache.get_item(&key)?.filter(|value| !value.is_none()) {
        return Ok(candidates);
    }
    // The host owns the miss threshold, initial scan, and registry replacement
    // check. Both direct candidate reads and fused reads use that same policy.
    readers
        .get_item(2)?
        .call1((registry, oracle_id, cache, key, grouping_batch))
}

pub(crate) fn visit_oracle_matches<'py>(
    programs: impl Iterator<Item = PyResult<Bound<'py, PyAny>>>,
    oracle_id: &Bound<'py, PyAny>,
    active_zone: Option<&Bound<'py, PyAny>>,
    event: Option<&Bound<'py, PyAny>>,
    require_handlers: bool,
    mut visit: impl FnMut(Bound<'py, PyAny>) -> PyResult<()>,
) -> PyResult<()> {
    let py = oracle_id.py();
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
        visit(program)?;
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
            && is_static_program(&candidate)?
        {
            programs.push(candidate);
        }
    }
    PyTuple::new(py, programs)
}
