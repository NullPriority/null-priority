//! Copiable identity forms, exact source retention, and incumbent expiry handling.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList};

use crate::python_scalar_bridge::{Value, attr, call, fields, get, map, truth, tuple, values};

const MODEL: &str = "quorune.replacement.face_status_copy";
const TRACK: &str = "retain_linked_copy_forms";
const COPY: &str = "copy_overrides";
const LEGACY: &str = "until_end_of_turn";
const PREVIOUS: &str = "copy_overrides_previous";
const IMM: &str = "quorune.replacement.immutable";
const ENTRY: &str = "quorune.entry_copy";
const OWNER: &str = "quorune.entry_results";

fn wrapped(error_type: &Value<'_>, message: &str) -> PyErr {
    match error_type.call1((message,)) {
        Ok(instance) => PyErr::from_value(instance),
        Err(error) => error,
    }
}

fn translate(error_type: &Value<'_>, failure: PyErr) -> PyErr {
    let py = error_type.py();
    let msg = match failure.value(py).str() {
        Ok(s) => s.to_string_lossy().into_owned(),
        Err(error) => return error,
    };
    let answer = wrapped(error_type, &msg);
    answer.set_cause(py, Some(failure));
    answer
}

fn history<'py>(card: &Value<'py>) -> PyResult<Value<'py>> {
    call(card.py(), MODEL, "current_copy_history", (card,), None)
}
fn copy_key<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
    attr(py, MODEL, "COPY_HISTORY_FIELD")
}
fn pop(value: &Value<'_>, key: &Value<'_>) -> PyResult<()> {
    value.call_method1("pop", (key, value.py().None()))?;
    Ok(())
}

fn annotate_history<'py>(card: &Value<'py>, history: &Value<'py>) -> PyResult<()> {
    let py = card.py();
    let annotations = card.getattr("annotations")?;
    let current = history.getattr("effective")?;
    let values = current.getattr("values")?;
    if values.is_none() {
        annotations.call_method1("pop", (COPY, py.None()))?;
    } else {
        annotations.set_item(COPY, call(py, IMM, "thaw_value", (values,), None)?)?;
    }
    card.setattr("shared_type_doors", current.getattr("doors")?)?;
    let key = copy_key(py)?;
    if truth(&history.getattr("ordered")?)? || get(&annotations, TRACK)?.is(&PyBool::new(py, true))
    {
        annotations.set_item(key, history.call_method0("to_dict")?)?;
    } else {
        pop(&annotations, &key)?;
    }
    let legacy = get(&annotations, LEGACY)?;
    if !legacy.is_none() {
        legacy.call_method1("pop", (PREVIOUS, py.None()))?;
    }
    Ok(())
}
fn retain(card: &Value<'_>) -> PyResult<()> {
    let annotations = card.getattr("annotations")?;
    if !get(&annotations, TRACK)?.is(&PyBool::new(card.py(), true)) {
        let value = history(card)?;
        annotations.set_item(TRACK, true)?;
        annotate_history(card, &value)?;
    }
    Ok(())
}
fn scoped_form<'py>(values: &Value<'py>, timestamp: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        values.py(),
        MODEL,
        "scoped_copy_form",
        (values,),
        Some(&fields!(values.py(),"timestamp"=>timestamp)),
    )
}

fn install<'py>(
    card: &Value<'py>,
    values: &Value<'py>,
    error_type: &Value<'py>,
    preserve: bool,
) -> PyResult<()> {
    let py = card.py();
    if !map(values)? || !values.contains(attr(py, ENTRY, "COPIABLE_ORACLE_FIELD")?)? {
        return Err(wrapped(error_type, "Prepared copy values are malformed"));
    }
    let annotations = card.getattr("annotations")?;
    annotations.set_item(COPY, call(py, IMM, "thaw_value", (values,), None)?)?;
    let doors = call(
        py,
        "quorune.shared_type_doors",
        "copied_room_door_ids",
        (values,),
        None,
    )?;
    if !doors.is_none() {
        let old = card.getattr("shared_type_doors")?;
        let printed = !old.is_none() && truth(&old.getattr("printed")?)?;
        card.setattr(
            "shared_type_doors",
            call(
                py,
                "quorune.shared_type_doors",
                "SharedTypeDoors",
                (doors,),
                Some(&fields!(py,"printed"=>printed)),
            )?,
        )?;
    }
    if call(
        py,
        "quorune.defined_token_faces",
        "defined_token_definition",
        (card,),
        None,
    )?
    .is_none()
        && !(preserve
            && card.getattr("object_kind")?.eq("card")?
            && !truth(&card.getattr("is_token")?)?)
    {
        let face = annotations
            .get_item(COPY)?
            .call_method1("get", (attr(py, ENTRY, "COPIABLE_FACE_FIELD")?,))?;
        card.setattr("active_face", face)?;
    }
    Ok(())
}

fn commit_prepared<'py>(
    record: &Value<'py>,
    card: &Value<'py>,
    kind: &Value<'py>,
    preserve: bool,
) -> PyResult<()> {
    let py = card.py();
    let payload = record.getattr("event")?.getattr("payload")?;
    let values = get(&payload, "entry_copy")?;
    let saved = payload.call_method1("get", (attr(py, MODEL, "ENTRY_COPY_HISTORY_FIELD")?,))?;
    if !saved.is_none() {
        let result = || -> PyResult<Value<'py>> {
            let history =
                attr(py, MODEL, "ScopedCopyValues")?.call_method1("from_dict", (saved,))?;
            if !truth(&history.getattr("ordered")?)?
                || !history
                    .getattr("effective")?
                    .getattr("values")?
                    .eq(&values)?
            {
                return Err(PyValueError::new_err(
                    "The prepared copy and copy history disagree",
                ));
            }
            Ok(history)
        };
        let history = result().map_err(|failure| {
            if failure.is_instance_of::<PyValueError>(py) {
                translate(kind, failure)
            } else {
                failure
            }
        })?;
        let next =
            history.call_method1("timestamp_effective", (card.getattr("zone_timestamp")?,))?;
        annotate_history(card, &next)?;
    } else if !values.is_none() {
        install(card, &values, kind, preserve)?;
    }
    Ok(())
}

fn begin_face<'py>(card: &Value<'py>, values: &Value<'py>) -> PyResult<()> {
    let py = card.py();
    let mode = attr(py, MODEL, "CopyExpiry")?.getattr("FACE_DOWN")?;
    let current = history(card)?;
    let form = scoped_form(values, &card.getattr("zone_timestamp")?)?;
    annotate_history(card, &current.call_method1("apply", (mode, form))?)
}

// The retained composition already contributes a timestamped layer 1a effect.
// The legacy unscoped representation assigns timestamp zero and would lose to it.
fn uses_temporary_history(card: &Value<'_>) -> PyResult<bool> {
    Ok(card
        .getattr("annotations")?
        .contains(copy_key(card.py())?)?
        || !card.getattr("permanent_composition")?.is_none())
}

fn temporary<'py>(card: &Value<'py>, values: &Value<'py>, timestamp: &Value<'py>) -> PyResult<()> {
    let py = card.py();
    let annotations = card.getattr("annotations")?;
    if uses_temporary_history(card)? {
        if !card.getattr("permanent_composition")?.is_none() && timestamp.extract::<i64>()? <= 0 {
            return Err(PyValueError::new_err(
                "A temporary copy of a composed permanent requires its effect timestamp",
            ));
        }
        let mode = attr(py, MODEL, "CopyExpiry")?.getattr("END_OF_TURN")?;
        let next = history(card)?.call_method1("apply", (mode, scoped_form(values, timestamp)?))?;
        return annotate_history(card, &next);
    }
    let previous = annotations.call_method1("setdefault", (LEGACY, PyDict::new(py)))?;
    if !previous.contains(PREVIOUS)? {
        let pre = call(py, "copy", "deepcopy", (get(&annotations, COPY)?,), None)?;
        previous.set_item(PREVIOUS, pre)?;
    }
    annotations.set_item(COPY, values)
}

fn persistent<'py>(card: &Value<'py>, values: &Value<'py>, host: &Value<'py>) -> PyResult<()> {
    let py = card.py();
    let class = attr(py, "quorune.abilities", "ActivatedAbility")?;
    let mut limited = Vec::new();
    for raw in values
        .call_method1("get", ("activated_abilities", tuple(py, &[])?))?
        .try_iter()?
    {
        let thawed = call(py, IMM, "thaw_value", (raw?,), None)?;
        let ability = class.call_method1("from_dict", (thawed,))?;
        if !ability.getattr("activation_limit")?.is_none() {
            limited.push(ability.getattr("ability_id")?);
        }
    }
    call(
        py,
        "quorune.activation_usage",
        "reset_copied_activation_usage",
        (card,),
        Some(&fields!(py,"ability_ids"=>tuple(py,&limited)?)),
    )?;
    call(
        py,
        "quorune.linked_ability_exile_state",
        "expire_linked_graveyard_entry_source",
        (card,),
        None,
    )?;
    let tracked = get(&card.getattr("annotations")?, TRACK)?.is(&PyBool::new(py, true));
    let timestamp = if tracked {
        host.call_method0("_next_zone_timestamp")?
    } else {
        call(py, "builtins", "int", (0,), None)?
    };
    let history = call(
        py,
        MODEL,
        "ScopedCopyValues",
        (scoped_form(values, &timestamp)?,),
        None,
    )?;
    annotate_history(card, &history)
}

fn expire<'py>(card: &Value<'py>, scale: &Value<'py>) -> PyResult<()> {
    let py = card.py();
    let annotations = card.getattr("annotations")?;
    call(
        py,
        "quorune.linked_ability_exile_state",
        "expire_linked_graveyard_entry_source",
        (card, scale),
        None,
    )?;
    if annotations.contains(copy_key(py)?)? {
        let retained = history(card)?;
        for row in retained.getattr("ordered")?.try_iter()? {
            if row?.get_item(0)?.eq(scale)? {
                return annotate_history(card, &retained.call_method1("expire", (scale,))?);
            }
        }
    } else if scale.eq(attr(py, MODEL, "CopyExpiry")?.getattr("END_OF_TURN")?)? {
        let legacy = get(&annotations, LEGACY)?;
        if truth(&legacy)? && legacy.contains(PREVIOUS)? {
            let previous = legacy.get_item(PREVIOUS)?;
            if previous.is_none() {
                annotations.call_method1("pop", (COPY, py.None()))?;
            } else {
                annotations.set_item(COPY, call(py, "copy", "deepcopy", (previous,), None)?)?;
            }
        }
    }
    Ok(())
}

#[pyclass(module = "_quorune_rules_native")]
pub struct EntryCopyIdentity;
#[pymethods]
impl EntryCopyIdentity {
    #[staticmethod]
    fn commit<'py>(
        prepared: &Value<'py>,
        card: &Value<'py>,
        error_type: &Value<'py>,
        preserve: bool,
    ) -> PyResult<()> {
        commit_prepared(prepared, card, error_type, preserve)
    }
    #[staticmethod]
    fn install<'py>(
        card: &Value<'py>,
        values: &Value<'py>,
        error_type: &Value<'py>,
        preserve: bool,
    ) -> PyResult<()> {
        install(card, values, error_type, preserve)
    }
    #[staticmethod]
    fn retain(card: &Value<'_>) -> PyResult<()> {
        retain(card)
    }
    #[staticmethod]
    fn install_history<'py>(card: &Value<'py>, history: &Value<'py>) -> PyResult<()> {
        annotate_history(card, history)
    }
    #[staticmethod]
    fn begin<'py>(card: &Value<'py>, values: &Value<'py>) -> PyResult<()> {
        begin_face(card, values)
    }
    #[staticmethod]
    fn requires_temporary_timestamp(card: &Value<'_>) -> PyResult<bool> {
        uses_temporary_history(card)
    }
    #[staticmethod]
    fn temporary<'py>(
        card: &Value<'py>,
        values: &Value<'py>,
        timestamp: &Value<'py>,
    ) -> PyResult<()> {
        temporary(card, values, timestamp)
    }
    #[staticmethod]
    fn persistent<'py>(card: &Value<'py>, values: &Value<'py>, host: &Value<'py>) -> PyResult<()> {
        persistent(card, values, host)
    }
    #[staticmethod]
    fn expire<'py>(card: &Value<'py>, scale: &Value<'py>) -> PyResult<()> {
        expire(card, scale)
    }
    #[staticmethod]
    fn depart(card: &Value<'_>) -> PyResult<()> {
        let py = card.py();
        let annotations = card.getattr("annotations")?;
        annotations.call_method1("pop", (TRACK, py.None()))?;
        let previous = annotations.call_method1("get", (copy_key(py)?,))?;
        if !previous.is_none() {
            let owner = attr(py, MODEL, "ScopedCopyValues")?;
            let decoded = owner.call_method1("from_dict", (previous,))?;
            annotate_history(card, &owner.call1((decoded.getattr("baseline")?,))?)?;
        }
        Ok(())
    }
}
