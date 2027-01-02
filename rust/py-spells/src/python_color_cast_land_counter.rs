use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, exact_int, fields, frozen_map, get, map, truth,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyModule, PyTuple};

const OWNER: &str = "quorune.rules.color_cast_land_counter";
const SUBSCRIPTIONS: &str = "quorune.rules.event_subscriptions";
const COLORS: [&str; 5] = ["white", "blue", "black", "red", "green"];
const SUBTYPES: [&str; 5] = ["plains", "island", "swamp", "mountain", "forest"];

#[pyfunction]
fn native_color_cast_basic_land_entry_counter(text: &str) -> Option<(String, String)> {
    let lower = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    let rest = lower.strip_prefix("whenever you cast a ")?;
    let (color, rest) = rest.split_once(" spell and whenever ")?;
    let rest = rest
        .strip_prefix("a ")
        .or_else(|| rest.strip_prefix("an "))?;
    let (subtype, result) = rest.split_once(" you control enters, ")?;
    (COLORS.contains(&color)
        && SUBTYPES.contains(&subtype)
        && result == "put a +1/+1 counter on target creature you control.")
        .then(|| (color.to_owned(), subtype.to_owned()))
}

fn target_schema(py: Python<'_>) -> PyResult<Value<'_>> {
    call(
        py,
        "quorune.compiler.direct_target",
        "direct_permanent_target_spec",
        ("target creature you control",),
        None,
    )?
    .call_method0("to_target_schema")
}

fn effect(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    Ok(fields!(py, "op" => "place_counters", "card" => "$target.0",
        "counter" => "+1/+1", "amount" => 1, "source" => "$source"))
}

fn cast_condition<'py>(py: Python<'py>, color: &str) -> PyResult<Value<'py>> {
    let binding = call(
        py,
        "quorune.compiler.spell_cast_predicates",
        "fixed_spell_cast_binding_spec",
        (format!("Whenever you cast a {color} spell, draw a card."),),
        None,
    )?;
    if binding.is_none() {
        return Err(PyValueError::new_err(
            "The canonical color-cast predicate is unavailable",
        ));
    }
    binding.getattr("subject")?.getattr("event_condition")
}

fn condition<'py>(py: Python<'py>, cast: &Value<'py>, subtype: &str) -> PyResult<Value<'py>> {
    let controller =
        fields!(py, "field" => "controller", "op" => "eq", "value" => "$source.controller");
    let subtype = fields!(py, "field" => "subtypes", "op" => "contains_any", "value" => PyList::new(py, [subtype])?);
    let land = fields!(py, "all" => PyList::new(py, [controller, subtype])?);
    let subscription = attr(py, SUBSCRIPTIONS, "FixedEventSubscription")?;
    let events = PyTuple::new(
        py,
        [
            subscription.call1(("spell.cast", cast))?,
            subscription.call1(("land.enter", land))?,
        ],
    )?;
    call(
        py,
        SUBSCRIPTIONS,
        "fixed_event_subscription_condition",
        (events,),
        None,
    )
}

fn original_condition(value: &Value<'_>) -> PyResult<bool> {
    if !map(value)? {
        return Ok(false);
    }
    let py = value.py();
    let observed = frozen_map(value)?;
    for color in COLORS {
        let cast = cast_condition(py, color)?;
        for subtype in SUBTYPES {
            if observed.eq(frozen_map(&condition(py, &cast, subtype)?)?)? {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

#[pyclass(module = "_np_rules_native")]
pub(super) struct ColorCastLandCounter;

#[pymethods]
impl ColorCastLandCounter {
    #[staticmethod]
    #[pyo3(name = "target_schema")]
    fn target(py: Python<'_>) -> PyResult<Value<'_>> {
        target_schema(py)
    }

    #[staticmethod]
    #[pyo3(name = "effect")]
    fn compiled_effect(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        effect(py)
    }

    #[staticmethod]
    #[pyo3(name = "condition")]
    fn compiled_condition<'py>(
        py: Python<'py>,
        color: &str,
        subtype: &str,
    ) -> PyResult<Value<'py>> {
        if !COLORS.contains(&color) || !SUBTYPES.contains(&subtype) {
            return Err(PyValueError::new_err(
                "The cast color and land subtype are closed",
            ));
        }
        condition(py, &cast_condition(py, color)?, subtype)
    }

    #[staticmethod]
    fn runtime_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        let py = program.py();
        let coverage = program.getattr("coverage")?;
        if !program
            .getattr("capability_dependencies")?
            .contains(attr(py, OWNER, "CAPABILITY")?)?
            && !coverage.contains(attr(py, OWNER, "MECHANIC")?)?
        {
            return Ok(PyTuple::empty(py).into_any());
        }
        let effects = program.getattr("effects")?;
        let target = program.getattr("target_schema")?;
        let fragment = attr(
            py,
            "quorune.ability_fragments",
            "CURRENT_ABILITY_FRAGMENT_COVERAGE",
        )?;
        let valid = program.getattr("event")?.eq("spell.cast")?
            && program.getattr("active_zone")?.eq("battlefield")?
            && truth(
                &program
                    .getattr("ability_id")?
                    .call_method1("startswith", ("trigger:",))?,
            )?
            && effects.len()? == 1
            && map(&effects.get_item(0)?)?
            && exact_int(&get(&effects.get_item(0)?, "amount")?, 1)?
            && frozen_map(&effects.get_item(0)?)?.eq(frozen_map(effect(py)?.as_any())?)?
            && map(&target)?
            && exact_int(&get(&target, "count")?, 1)?
            && frozen_map(&target)?.eq(frozen_map(&target_schema(py)?)?)?
            && program.getattr("cost_schema")?.is_none()
            && !truth(&program.getattr("handlers")?)?
            && program.getattr("trigger_limit")?.is_none()
            && coverage.contains(fragment)?
            && original_condition(&program.getattr("event_condition")?)?;
        if !valid {
            return Err(PyValueError::new_err(
                "The color-cast and basic-land entry counter require both original typed subscriptions",
            ));
        }
        attr(py, OWNER, "DEPENDENCIES")
    }
}

pub(super) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<ColorCastLandCounter>()?;
    module.add_function(wrap_pyfunction!(
        native_color_cast_basic_land_entry_counter,
        module
    )?)?;
    Ok(())
}
