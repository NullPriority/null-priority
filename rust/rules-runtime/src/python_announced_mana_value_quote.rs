//! Price and project the existing cast quote, carrying one common X to both bounds.

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList};

use crate::python_announced_graveyard_animation::AnnouncedGraveyardAnimation as Animated;
use crate::python_scalar_bridge::{
    Value, attr, call, dict_copy, fields, get, map, string, truth, tuple, values,
};

const RULES: &str = "quorune.rules.announced_mana_value_target";
const LIMIT: &str = "announced_mana_value_limit";

fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
fn integer(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}
fn flag(module: &str, name: &str, arg: &Value<'_>) -> PyResult<bool> {
    truth(&call(arg.py(), module, name, (arg,), None)?)
}
fn restore<'py>(option: &Value<'py>, wire: &Bound<'py, PyDict>) -> PyResult<Value<'py>> {
    option.get_type().call_method1("from_dict", (wire,))
}
fn layout<'py>(schema: &Value<'py>, x: &Value<'py>) -> PyResult<Bound<'py, PyDict>> {
    Ok(call(
        schema.py(),
        RULES,
        "bind_announced_mana_value_limit",
        (schema, x),
        None,
    )?
    .cast_into::<PyDict>()?)
}

fn option<'py>(
    schema: &Value<'py>,
    option: &Value<'py>,
    response: &Value<'py>,
    hint: bool,
    has_x: bool,
    target_limit: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = schema.py();
    if !flag(RULES, "has_announced_mana_value_limit", schema)? {
        return Ok(option.clone());
    }
    if !has_x || !get(option, "target_schema")?.is_none() {
        return Ok(none(py));
    }
    let mut x = get(response, "x")?;
    if hint || x.is_none() {
        x = call(py, "builtins", "int", (0,), None)?;
    }
    let zero = get(option, "x_value_policy")?.eq("zero")?;
    let bound = match layout(schema, &x) {
        Err(error)
            if error.is_instance_of::<PyTypeError>(py)
                || error.is_instance_of::<PyValueError>(py) =>
        {
            return Ok(none(py));
        }
        result => result?,
    };
    if hint && !zero {
        let equal = flag(RULES, "has_cast_x_equality", schema)?;
        bound.del_item(if equal {
            "mana_value"
        } else {
            "mana_value_max"
        })?;
        let many = Animated::marked_schema(schema)?
            || truth(&get(bound.as_any(), "distinct_mana_values")?)?;
        if many {
            if !integer(target_limit) || target_limit.lt(0)? {
                return Ok(none(py));
            }
            bound.set_item("up_to", target_limit)?;
        }
    }
    let result = dict_copy(option)?;
    result.set_item("target_schema", bound)?;
    result.set_item(LIMIT, true)?;
    Ok(result.into_any())
}

fn quoted_x<'py>(option: &Value<'py>) -> PyResult<Value<'py>> {
    let py = option.py();
    if get(option, "x_value_policy")?.eq("zero")? {
        return call(py, "builtins", "int", (0,), None);
    }
    let empty = PyDict::new(py);
    let choices = option.call_method1("get", ("choice_schema", &empty))?;
    let x = choices.call_method1("get", ("x", &empty))?;
    get(&x, "maximum")
}
fn required_x<'py>(host: &Value<'py>, reference: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        host.py(),
        "math",
        "ceil",
        (target_value(host, reference)?,),
        None,
    )
}
fn target_value<'py>(host: &Value<'py>, reference: &Value<'py>) -> PyResult<Value<'py>> {
    let row = host.call_method1("_target_snapshot", (reference,))?;
    if get(&row, "category")?.eq("spell")? {
        return call(
            host.py(),
            "quorune.rules.stack_counter_followup",
            "captured_stack_target_mana_value",
            (host, reference),
            None,
        );
    }
    row.get_item("mana_value")
}
fn quote<'py>(
    host: &Value<'py>,
    option: &Value<'py>,
    schema: &Value<'py>,
    declared: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let raw = option.call_method0("to_dict")?.cast_into::<PyDict>()?;
    let mut max = quoted_x(raw.as_any())?;
    if !integer(&max) || max.lt(0)? {
        return Ok(none(py));
    }
    if !declared.is_none() {
        if !integer(declared) || declared.lt(0)? || declared.gt(&max)? {
            return Ok(none(py));
        }
        max = declared.clone();
        let choices = get(raw.as_any(), "choice_schema")?;
        if !choices.is_none() && choices.contains("x")? {
            let x = choices.get_item("x")?;
            for field in ["minimum", "maximum", "default"] {
                x.set_item(field, &max)?;
            }
        }
    }
    let equality = flag(RULES, "has_cast_x_equality", schema)?;
    let bound = layout(schema, &max)?;
    let cap = bound.as_any().get_item(if equality {
        "mana_value"
    } else {
        "mana_value_max"
    })?;
    let exact =
        equality && (!declared.is_none() || get(raw.as_any(), "x_value_policy")?.eq("zero")?);
    let field = if exact {
        "mana_value"
    } else {
        "mana_value_max"
    };
    let many = flag(RULES, "has_distinct_own_graveyard_mana_value_limit", schema)?
        || Animated::marked_schema(schema)?;
    let frames_key = attr(py, "quorune.rules.casting.spell_text", "CAST_TEXT_FRAMES")?;
    let target = raw.as_any().get_item("target_schema")?;
    let group_id = if raw.contains(&frames_key)? {
        if many {
            return Ok(none(py));
        }
        let group = raw
            .as_any()
            .get_item(frames_key)?
            .get_item(0)?
            .get_item("groups")?;
        let ids = values(&group.call_method0("values")?)?;
        if ids.len() != 1 {
            return Err(PyValueError::new_err(
                "Cast text frame needs one target group",
            ));
        }
        let id = ids[0].clone();
        let changed = PyList::empty(py);
        for row in target.get_item("groups")?.try_iter()? {
            let row = row?;
            if row.get_item("id")?.eq(&id)? {
                let revised = dict_copy(&row)?;
                revised.set_item(field, &cap)?;
                changed.append(revised)?;
            } else {
                changed.append(row)?;
            }
        }
        target.set_item("groups", changed)?;
        id
    } else {
        target.set_item(field, &cap)?;
        if many {
            let up = call(
                py,
                "builtins",
                "min",
                (target.get_item("up_to")?, bound.as_any().get_item("up_to")?),
                None,
            )?;
            target.set_item("up_to", up)?;
        }
        call(py, "quorune.targets", "target_plan", (&target,), None)?
            .getattr("groups")?
            .get_item(0)?
            .getattr("group_id")?
    };
    raw.set_item("x_bound_group", &group_id)?;
    if equality {
        raw.set_item("announced_x_equality", true)?;
    }
    let witness = get(raw.as_any(), "target_cost_witness")?;
    if !witness.is_none() {
        let refs = witness.get_item("targets")?.get_item(group_id)?;
        if !many && refs.len()? != 1 {
            return Ok(none(py));
        }
        if many
            && call(py, "builtins", "len", (&refs,), None)?
                .gt(bound.as_any().get_item("up_to")?)?
        {
            return Ok(none(py));
        }
        let target_max = PyDict::new(py);
        for reference in refs.try_iter()? {
            let reference = reference?;
            let required = required_x(host, &reference)?;
            if required.gt(&max)? {
                return Ok(none(py));
            }
            if equality {
                if !target_value(host, &reference)?.eq(&required)? || exact && !required.eq(&max)? {
                    return Ok(none(py));
                }
                target_max.set_item(reference, required)?;
            } else {
                target_max.set_item(reference, &max)?;
            }
        }
        raw.set_item("target_x_maxima", target_max)?;
    }
    restore(option, &raw)
}

fn public_bounds<'py>(
    host: &Value<'py>,
    schema: &Value<'py>,
    option: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    if !truth(&get(option, LIMIT)?)? {
        return Ok(schema.clone());
    }
    let result = dict_copy(schema)?;
    let max = quoted_x(option)?;
    let empty = PyDict::new(py);
    let target_max = option.call_method1("get", ("target_x_maxima", &empty))?;
    let group_id = option.get_item("x_bound_group")?;
    let mut groups = get(schema, "groups")?;
    if groups.is_none() {
        let mode = attr(
            py,
            "quorune.rules.announced_x_ordered_modes",
            "CREATURE_EXILE_MODE",
        )?;
        let modes = schema.call_method1("get", ("mode_schemas", &empty))?;
        let matched = modes.call_method1("get", (mode,))?;
        if matched.is_none() {
            return Ok(schema.clone());
        }
        groups = matched.get_item("groups")?;
    }
    let groups = values(&groups)?;
    let equal = get(option, "announced_x_equality")?.is(&pyo3::types::PyBool::new(py, true));
    let target = groups
        .iter()
        .find(|row| {
            row.get_item("id")
                .and_then(|id| id.eq(&group_id))
                .unwrap_or(false)
        })
        .ok_or_else(|| PyValueError::new_err("Announced quote missing its target group"))?;
    let legal = target.get_item("legal_refs")?;
    let allowed = PyDict::new(py);
    for reference in legal.try_iter()? {
        let reference = reference?;
        let required = required_x(host, &reference)?;
        if equal && !target_value(host, &reference)?.eq(&required)? {
            continue;
        }
        allowed.set_item(
            &reference,
            fields!(py,"minimum"=>&required,"maximum"=>if equal{required.clone()}
            else{target_max.call_method1("get",(&reference,&max))?}),
        )?;
    }
    if equal && allowed.len() != legal.len()? {
        let revised = PyList::empty(py);
        let available = pyo3::types::PySet::empty(py)?;
        for row in groups {
            let row = dict_copy(&row)?;
            if row.as_any().get_item("id")?.eq(&group_id)? {
                row.set_item("legal_refs", allowed.keys())?;
            }
            for reference in row.as_any().get_item("legal_refs")?.try_iter()? {
                available.add(reference?)?;
            }
            revised.append(row)?;
        }
        let filtered = PyList::empty(py);
        for reference in schema.get_item("legal_refs")?.try_iter()? {
            let reference = reference?;
            if available.contains(&reference)? {
                filtered.append(reference)?;
            }
        }
        result.set_item("groups", revised)?;
        result.set_item("legal_refs", filtered)?;
    }
    result.set_item("x_bound_group", group_id)?;
    result.set_item("x_bounds_by_ref", allowed)?;
    Ok(result.into_any())
}

#[pyclass(module = "_quorune_rules_native")]
pub struct AnnouncedManaValueQuote;
#[pymethods]
impl AnnouncedManaValueQuote {
    #[staticmethod]
    fn attach<'py>(
        schema: &Value<'py>,
        option: &Value<'py>,
        response: &Value<'py>,
        hint: bool,
        has_x: bool,
        target_limit: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        self::option(schema, option, response, hint, has_x, target_limit)
    }
    #[staticmethod]
    fn maximum<'py>(option: &Value<'py>) -> PyResult<Value<'py>> {
        quoted_x(option)
    }
    #[staticmethod]
    fn minimum<'py>(host: &Value<'py>, reference: &Value<'py>) -> PyResult<Value<'py>> {
        required_x(host, reference)
    }
    #[staticmethod]
    fn quote<'py>(
        host: &Value<'py>,
        option: &Value<'py>,
        schema: &Value<'py>,
        declared: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        quote(host, option, schema, declared)
    }
    #[staticmethod]
    fn public<'py>(
        host: &Value<'py>,
        schema: &Value<'py>,
        option: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        public_bounds(host, schema, option)
    }
}
