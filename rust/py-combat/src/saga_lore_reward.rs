use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, exact_int, fields, frozen_map, get, map, truth,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyModule, PyString, PyTuple};
use std::collections::HashSet;

const OWNER: &str = "quorune.rules.saga_lore_reward";
const FIELD: &str = "saga_lore_reward_version";

#[pyfunction]
fn native_saga_lore_reward_text(
    body: &str,
    names: Vec<String>,
    regex: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let matched = regex.call_method1("fullmatch", (
        r"You may remove a lore counter from each of any number of Sagas you control\. Put a \+1/\+1 counter on (?P<source>.+?) for each lore counter removed this way\.",
        body,
        regex.getattr("I")?,
    ))?;
    if matched.is_none() {
        return Ok(false);
    }
    let source: String = matched.get_item("source")?.extract()?;
    let source = source.to_lowercase();
    Ok(source == "this creature" || names.iter().any(|name| name.to_lowercase() == source))
}

#[pyfunction]
fn native_can_harvest_saga_lore(subtypes: Vec<String>, lore_counters: i64) -> bool {
    lore_counters > 0 && subtypes.iter().any(|subtype| subtype == "saga")
}

#[pyfunction]
fn native_saga_lore_reward_count(removed: Vec<i64>, exact_source_live: bool) -> PyResult<i64> {
    if removed.iter().any(|value| !matches!(*value, 0 | 1)) {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Each selected Saga can contribute no more than one committed lore removal",
        ));
    }
    Ok(if exact_source_live {
        removed.into_iter().sum()
    } else {
        0
    })
}

#[pyclass(module = "_np_rules_native")]
pub(super) struct SagaLoreReward;

#[pymethods]
impl SagaLoreReward {
    #[staticmethod]
    #[pyo3(signature = (actor="$controller"))]
    fn choice<'py>(py: Python<'py>, actor: &str) -> PyResult<Bound<'py, PyDict>> {
        let result = fields!(py, "op" => "choose_objects", "player" => actor);
        result.set_item(FIELD, 1)?;
        Ok(result)
    }

    #[staticmethod]
    fn source_attack_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        Ok(fields!(py, "field" => "card", "op" => "eq", "value" => "$source.ref"))
    }

    #[staticmethod]
    #[pyo3(signature = (effect, actor="$controller"))]
    fn validate(effect: &Value<'_>, actor: &str) -> PyResult<()> {
        if !map(effect)?
            || !exact_int(&get(effect, FIELD)?, 1)?
            || !frozen_map(effect)?.eq(frozen_map(Self::choice(effect.py(), actor)?.as_any())?)?
        {
            return Err(PyValueError::new_err(
                "Lore reward requires the complete untargeted controlled Saga choice",
            ));
        }
        Ok(())
    }

    #[staticmethod]
    fn runtime_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        let py = program.py();
        let effects = program.getattr("effects")?;
        let handlers = program.getattr("handlers")?;
        let nested = call(
            py,
            "quorune.rules.effect_shape_walkers",
            "nested_effects",
            ((&effects, &handlers),),
            None,
        )?;
        let mut marked = Vec::new();
        for row in nested.try_iter()? {
            let row = row?;
            if row.contains(FIELD)? {
                marked.push(row);
            }
        }
        if marked.is_empty()
            && !program.getattr("capability_dependencies")?.contains(attr(
                py,
                OWNER,
                "CAPABILITY",
            )?)?
        {
            return Ok(PyTuple::empty(py).into_any());
        }
        let condition = program.getattr("event_condition")?;
        if marked.len() != 1
            || effects.len()? != 1
            || !effects.get_item(0)?.eq(&marked[0])?
            || truth(&handlers)?
            || !program.getattr("cost_schema")?.is_none()
            || !program.getattr("target_schema")?.is_none()
            || !program.getattr("trigger_limit")?.is_none()
            || !program.getattr("event")?.eq("creature.attacks")?
            || !program.getattr("active_zone")?.eq("battlefield")?
            || condition.is_none()
            || !frozen_map(&condition)?
                .eq(frozen_map(Self::source_attack_condition(py)?.as_any())?)?
        {
            return Err(PyValueError::new_err(
                "Lore reward requires its exact original untargeted attack trigger",
            ));
        }
        Self::validate(&marked[0], "$controller")?;
        attr(py, OWNER, "DEPENDENCIES")
    }

    #[staticmethod]
    fn reward<'py>(
        py: Python<'py>,
        selected_source: &Value<'py>,
        count: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let effect = fields!(py, "op" => "place_counters", "card" => selected_source, "counter" => "+1/+1",
            "amount" => count, "source" => selected_source);
        frozen_map(effect.as_any())
    }

    #[staticmethod]
    fn validate_intent(
        actor: &Value<'_>,
        stack_ref: &Value<'_>,
        selected: &Value<'_>,
    ) -> PyResult<()> {
        let error = || {
            PyValueError::new_err(
                "Lore reward requires distinct original Saga incarnations and its resolving trigger",
            )
        };
        if !actor.is_exact_instance_of::<PyString>()
            || !truth(actor)?
            || !stack_ref.is_exact_instance_of::<PyString>()
            || !truth(stack_ref)?
            || !selected.is_exact_instance_of::<PyTuple>()
            || selected.len()? == 0
        {
            return Err(error());
        }
        let identity = attr(
            actor.py(),
            "quorune.continuous_effect_model",
            "ContinuousObjectIdentity",
        )?;
        let mut objects = HashSet::new();
        for row in selected.try_iter()? {
            let row = row?;
            if !row.is_instance(&identity)?
                || !objects.insert(row.getattr("object_id")?.extract::<String>()?)
            {
                return Err(error());
            }
        }
        Ok(())
    }
}

#[pyfunction]
fn native_saga_budgeted_graveyard_return_source(body: &str) -> Option<String> {
    const PREFIX: &str = concat!(
        "return any number of target creature cards with total mana value 6 or less ",
        "from your graveyard to the battlefield. exile "
    );
    const SUFFIX: &str = ", then return it to the battlefield (front face up).";
    let material = body.split_whitespace().collect::<Vec<_>>().join(" ");
    let lowered = material.to_ascii_lowercase();
    let source = lowered.strip_prefix(PREFIX)?.strip_suffix(SUFFIX)?;
    if source.trim() != source || source.is_empty() {
        return None;
    }
    Some(material[PREFIX.len()..PREFIX.len() + source.len()].to_owned())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_saga_budgeted_graveyard_return_source,
        module
    )?)?;
    module.add_class::<SagaLoreReward>()?;
    module.add_function(wrap_pyfunction!(native_saga_lore_reward_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_can_harvest_saga_lore, module)?)?;
    module.add_function(wrap_pyfunction!(native_saga_lore_reward_count, module)?)?;
    Ok(())
}
