use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_int, fields, frozen_map, get, map, truth,
};
use pyo3::exceptions::{PyKeyError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyModule, PyTuple};

const OWNER: &str = "quorune.rules.combat_source_power_subtype";
const COUNTERS: &str = "quorune.counter_placement_sets";
const FIELD: &str = "source_power_optional_subtype_version";

#[pyfunction]
fn native_combat_source_power_subtype_body(text: &str) -> Option<String> {
    let normalized = text.to_ascii_lowercase();
    let prefix = "put a number of +1/+1 counters equal to ";
    let suffix = "'s power on up to one other target creature. that creature becomes a mutant in addition to its other types.";
    let source = normalized.strip_prefix(prefix)?.strip_suffix(suffix)?;
    if source.trim() != source || source.is_empty() {
        return None;
    }
    Some(source.to_owned())
}

fn schema(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    Ok(fields!(py, "zones" => PyList::new(py, ["battlefield"])?,
        "categories" => PyList::new(py, ["permanent"])?,
        "types_any" => PyList::new(py, ["creature"])?, "up_to" => 1, "source_exclusion" => true))
}

fn subtype_effect(py: Python<'_>) -> PyResult<Value<'_>> {
    call(
        py,
        "quorune.zone_object_subtype_grants",
        "targeted_creature_subtype_effect",
        ("mutant",),
        None,
    )
}

fn is_marked(row: &Value<'_>) -> PyResult<bool> {
    Ok(map(row)? && exact_int(&get(row, FIELD)?, 1)?)
}

fn unmark<'py>(row: &Value<'py>) -> PyResult<Bound<'py, PyDict>> {
    let thawed = call(
        row.py(),
        "quorune.replacement.immutable",
        "thaw_value",
        (row,),
        None,
    )?;
    let result = dict_copy(&thawed)?;
    result.del_item(FIELD)?;
    Ok(result)
}

#[pyclass(module = "_np_rules_native")]
pub(super) struct CombatSourcePowerSubtype;

#[pymethods]
impl CombatSourcePowerSubtype {
    #[staticmethod]
    fn target_schema(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        schema(py)
    }

    #[staticmethod]
    fn effects(py: Python<'_>) -> PyResult<Bound<'_, PyTuple>> {
        let counter = dict_copy(&call(
            py,
            COUNTERS,
            "source_power_combat_target_counter_effect",
            (),
            None,
        )?)?;
        let subtype = dict_copy(&subtype_effect(py)?)?;
        for row in [&counter, &subtype] {
            row.set_item(FIELD, 1)?;
        }
        PyTuple::new(py, [counter, subtype])
    }

    #[staticmethod]
    fn node_capabilities<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = effects.py();
        let none = PyTuple::empty(py);
        if !mechanics.contains(attr(py, OWNER, "MECHANIC")?)?
            || effects.len()? != 2
            || !map(target)?
            || !exact_int(&get(target, "up_to")?, 1)?
            || !frozen_map(target)?.eq(frozen_map(schema(py)?.as_any())?)?
        {
            return Ok(none.into_any());
        }
        let first = effects.get_item(0)?;
        let second = effects.get_item(1)?;
        if !is_marked(&first)? || !is_marked(&second)? {
            return Ok(none.into_any());
        }
        if let Err(error) = call(
            py,
            COUNTERS,
            "source_power_combat_counter_projection",
            (unmark(&first)?,),
            None,
        ) {
            if error.is_instance_of::<PyTypeError>(py)
                || error.is_instance_of::<PyValueError>(py)
                || error.is_instance_of::<PyKeyError>(py)
            {
                return Ok(none.into_any());
            }
            return Err(error);
        }
        if !unmark(&second)?.eq(subtype_effect(py)?)? {
            return Ok(none.into_any());
        }
        attr(py, OWNER, "DEPENDENCIES")
    }

    #[staticmethod]
    fn runtime_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        let py = program.py();
        let effects = program.getattr("effects")?;
        let declared = call(
            py,
            "builtins",
            "getattr",
            (program, "capability_dependencies", PyTuple::empty(py)),
            None,
        )?;
        let mut marked = declared.contains(attr(py, OWNER, "CAPABILITY")?)?;
        for effect in effects.try_iter()? {
            marked |= effect?.contains(FIELD)?;
        }
        if !marked {
            return Ok(PyTuple::empty(py).into_any());
        }
        let coverage = program.getattr("coverage")?;
        let needed =
            Self::node_capabilities(&effects, &program.getattr("target_schema")?, &coverage)?;
        let condition = program.getattr("event_condition")?;
        if !truth(&needed)?
            || !program.getattr("event")?.eq("step.begin")?
            || !program.getattr("active_zone")?.eq("battlefield")?
            || condition.is_none()
            || !frozen_map(&condition)?.eq(frozen_map(&attr(
                py,
                COUNTERS,
                "SOURCE_POWER_COMBAT_COUNTER_CONDITION",
            )?)?)?
            || !truth(
                &program
                    .getattr("ability_id")?
                    .call_method1("startswith", ("trigger:",))?,
            )?
            || truth(&program.getattr("handlers")?)?
            || !program.getattr("cost_schema")?.is_none()
            || !coverage.contains(attr(
                py,
                "quorune.ability_fragments",
                "CURRENT_ABILITY_FRAGMENT_COVERAGE",
            )?)?
        {
            return Err(PyValueError::new_err(
                "Source-power subtype result requires the original beginning-of-combat trigger",
            ));
        }
        Ok(needed)
    }

    #[staticmethod]
    fn bind_effect<'py>(item: &Value<'py>, raw: &Value<'py>) -> PyResult<Value<'py>> {
        if !raw.contains(FIELD)? {
            return Ok(raw.clone());
        }
        if !is_marked(raw)? {
            return Err(PyValueError::new_err(
                "Optional source-power result marker is malformed",
            ));
        }
        let targets = item.getattr("targets")?;
        if targets.len()? > 1 {
            return Err(PyValueError::new_err(
                "Optional source-power result has too many targets",
            ));
        }
        if !truth(&targets)? || targets.get_item(0)?.is_none() {
            return Ok(raw.py().None().into_bound(raw.py()));
        }
        let result = dict_copy(raw)?;
        result.del_item(FIELD)?;
        Ok(result.into_any())
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<CombatSourcePowerSubtype>()?;
    module.add_function(wrap_pyfunction!(
        native_combat_source_power_subtype_body,
        module
    )?)?;
    Ok(())
}
