use np_python_bridge::python_scalar_bridge::{Value, attr, call, fields, frozen_map, truth};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyModule, PyTuple};

const OWNER: &str = "quorune.rules.death_or_exile";
const OTHER: &str = "other-creature-death-or-exile";
const OWN: &str = "source-power-death-or-exile";

#[pyfunction]
fn native_other_creature_death_or_exile(text: &str) -> Option<String> {
    let lower = text.to_lowercase();
    let rest = lower.strip_prefix(
        "whenever another creature you control dies or is put into exile, put a +1/+1 counter on ",
    )?;
    let source = rest.strip_suffix(" and you gain 1 life.")?;
    if source.is_empty() || source.trim() != source {
        return None;
    }
    Some(source.to_owned())
}

#[pyfunction]
fn native_self_power_death_or_exile(text: &str) -> Option<String> {
    let lower = text.to_lowercase();
    let rest = lower.strip_prefix("when ")?;
    let source=rest.strip_suffix(" dies or is put into exile while its power is 4 or greater, destroy up to one target nonland permanent.")?;
    if source.is_empty() || source.trim() != source {
        return None;
    }
    Some(source.to_owned())
}

#[pyfunction]
fn native_coin_creature_departure_return(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Whenever a creature with a coin counter on it dies or is put into exile, ",
        "return that card to the battlefield under your control.",
    ))
}

fn condition(py: Python<'_>, other: bool) -> PyResult<Bound<'_, PyDict>> {
    let mut parts = vec![
        fields!(py, "field" => "from", "op" => "eq", "value" => "battlefield"),
        fields!(py, "field" => "to", "op" => "in", "value" => PyList::new(py, ["graveyard", "exile"])?),
    ];
    if other {
        parts.extend([
            fields!(py, "field" => "previous_controller", "op" => "eq", "value" => "$source.controller"),
            fields!(py, "field" => "types", "op" => "contains_any", "value" => PyList::new(py, ["creature"])?),
            fields!(py, "field" => "card_object_identity", "op" => "ne", "value" => "$source.logical_object_id"),
        ]);
    } else {
        parts.extend([
            fields!(py, "field" => "card_object_identity", "op" => "eq", "value" => "$source.logical_object_id"),
            fields!(py, "field" => "power", "op" => "gte", "value" => 4),
        ]);
    }
    Ok(fields!(py, "all" => PyList::new(py, parts)?))
}

fn effects(py: Python<'_>, other: bool) -> PyResult<Bound<'_, PyTuple>> {
    if other {
        return PyTuple::new(
            py,
            [
                fields!(py, "op" => "place_counters", "card" => "$source.zone_object",
                "counter" => "+1/+1", "amount" => 1, "source" => "$source"),
                fields!(py, "op" => "life", "player" => "$controller", "delta" => 1),
            ],
        );
    }
    PyTuple::new(py, [fields!(py, "op" => "destroy", "card" => "$target.0")])
}

fn target(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    Ok(fields!(py, "zones" => PyList::new(py, ["battlefield"])?,
        "categories" => PyList::new(py, ["permanent"])?,
        "types_none" => PyList::new(py, ["land"])?, "up_to" => 1))
}

fn effect_matches(actual: &Value<'_>, other: bool) -> PyResult<bool> {
    let expected = effects(actual.py(), other)?;
    if actual.len()? != expected.len() {
        return Ok(false);
    }
    for (index, row) in expected.iter().enumerate() {
        if !frozen_map(&actual.get_item(index)?)?.eq(frozen_map(&row)?)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn target_matches(actual: &Value<'_>, other: bool) -> PyResult<bool> {
    if other {
        return Ok(!truth(actual)?);
    }
    if actual.is_none() {
        return Ok(false);
    }
    frozen_map(actual)?.eq(frozen_map(target(actual.py())?.as_any())?)
}

fn dependencies(py: Python<'_>, other: bool) -> PyResult<Value<'_>> {
    attr(
        py,
        OWNER,
        if other {
            "OTHER_DEPENDENCIES"
        } else {
            "SELF_DEPENDENCIES"
        },
    )
}

#[pyclass(module = "_np_rules_native")]
pub(super) struct DeathOrExile;

#[pymethods]
impl DeathOrExile {
    #[staticmethod]
    fn other_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        condition(py, true)
    }

    #[staticmethod]
    fn self_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        condition(py, false)
    }

    #[staticmethod]
    fn other_effects(py: Python<'_>) -> PyResult<Bound<'_, PyTuple>> {
        effects(py, true)
    }

    #[staticmethod]
    fn self_effects(py: Python<'_>) -> PyResult<Bound<'_, PyTuple>> {
        effects(py, false)
    }

    #[staticmethod]
    fn self_target(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        target(py)
    }

    #[staticmethod]
    fn runtime_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        let py = program.py();
        let declared = call(
            py,
            "builtins",
            "getattr",
            (program, "capability_dependencies", PyTuple::empty(py)),
            None,
        )?;
        let coverage = program.getattr("coverage")?;
        let other =
            declared.contains(attr(py, OWNER, "OTHER_CAPABILITY")?)? || coverage.contains(OTHER)?;
        let own =
            declared.contains(attr(py, OWNER, "SELF_CAPABILITY")?)? || coverage.contains(OWN)?;
        if !other && !own {
            return Ok(PyTuple::empty(py).into_any());
        }
        if other == own
            || !program.getattr("event")?.eq("permanent.leave")?
            || !program.getattr("active_zone")?.eq("battlefield")?
            || !truth(
                &program
                    .getattr("ability_id")?
                    .call_method1("startswith", ("trigger:",))?,
            )?
            || !program.getattr("cost_schema")?.is_none()
            || truth(&program.getattr("handlers")?)?
            || !program.getattr("trigger_limit")?.is_none()
            || !coverage.contains(attr(
                py,
                "quorune.ability_fragments",
                "CURRENT_ABILITY_FRAGMENT_COVERAGE",
            )?)?
        {
            return Err(PyValueError::new_err(
                "Death-or-exile trigger requires its original battlefield observer",
            ));
        }
        let observed = program.getattr("event_condition")?;
        if observed.is_none()
            || !frozen_map(&observed)?.eq(frozen_map(condition(py, other)?.as_any())?)?
            || !effect_matches(&program.getattr("effects")?, other)?
            || !target_matches(&program.getattr("target_schema")?, other)?
        {
            return Err(PyValueError::new_err(
                "Death-or-exile trigger changed its controller, source or result",
            ));
        }
        dependencies(py, other)
    }

    #[staticmethod]
    fn node_capabilities<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        if mechanics.contains(OTHER)? && effect_matches(effects, true)? && target.is_none() {
            return dependencies(effects.py(), true);
        }
        if mechanics.contains(OWN)?
            && effect_matches(effects, false)?
            && target_matches(target, false)?
        {
            return dependencies(effects.py(), false);
        }
        Ok(PyTuple::empty(effects.py()).into_any())
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<DeathOrExile>()?;
    module.add_function(wrap_pyfunction!(
        native_other_creature_death_or_exile,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_self_power_death_or_exile, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_coin_creature_departure_return,
        module
    )?)?;
    Ok(())
}
