//! Closed target occurrence and fixed controller payment authority.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList, PyString};

type Object<'py> = Bound<'py, PyAny>;
const SCOPE_FIELD: &str = "target_announcement_payment_scope";
const PROTECTED: &str = "controller_or_controlled_permanent";
const PRESSURE: &str =
    r"counter that spell or ability unless its controller pays \{(?P<price>[12])\}[.]?";
const STACK_KINDS: &[&str] = &[
    "spell",
    "spell_copy",
    "activated_ability",
    "triggered_ability",
    "activated_ability_copy",
    "triggered_ability_copy",
];

fn exact_text(value: &Object<'_>) -> Option<String> {
    if !value.is_exact_instance_of::<PyString>() {
        return None;
    }
    value
        .extract::<String>()
        .ok()
        .filter(|word| !word.is_empty())
}

fn integer(value: &Object<'_>, expected: i64) -> bool {
    value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().ok() == Some(expected)
}

fn get<'py>(mapping: &Object<'py>, key: &str) -> PyResult<Object<'py>> {
    mapping.call_method1("get", (key,))
}

#[pyfunction]
fn native_target_occurrence_text<'py>(text: &str, regex: &Object<'py>) -> PyResult<Object<'py>> {
    const OCCURRENCE: &str = concat!(
        r"^(?:When|Whenever) (?P<subject>.+?) becomes the target of a ",
        r"(?P<kind>spell or ability|spell|ability)(?:(?P<opponent> an opponent controls)|(?P<own> you control))?, ",
        r"(?P<body>.+)$",
    );
    let matched = regex.call_method1("fullmatch", (OCCURRENCE, text, regex.getattr("I")?))?;
    if matched.is_none() {
        return Ok(matched);
    }
    let kind = matched.get_item("kind")?.extract::<String>()?;
    let subject = matched.get_item("subject")?.extract::<String>()?;
    if (!matched.get_item("own")?.is_none() && !kind.eq_ignore_ascii_case("spell"))
        || (subject.eq_ignore_ascii_case("a permanent you control")
            && (matched.get_item("opponent")?.is_none()
                || !kind.eq_ignore_ascii_case("spell or ability")))
    {
        return Ok(regex.py().None().into_bound(regex.py()));
    }
    matched.call_method0("groupdict")
}

#[pyfunction]
fn native_target_tax_text(body: &Object<'_>, regex: &Object<'_>) -> PyResult<Option<i64>> {
    let matched = regex.call_method1("fullmatch", (PRESSURE, body, regex.getattr("I")?))?;
    if matched.is_none() {
        return Ok(None);
    }
    Ok(Some(if matched.get_item("price")?.eq("1")? {
        1
    } else {
        2
    }))
}

fn condition_leaf<'py>(
    py: Python<'py>,
    name: &str,
    operator: &str,
    value: &str,
) -> PyResult<Bound<'py, PyDict>> {
    let leaf = PyDict::new(py);
    leaf.set_item("field", name)?;
    leaf.set_item("op", operator)?;
    leaf.set_item("value", value)?;
    Ok(leaf)
}

#[pyfunction]
fn native_protected_target_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let shape = PyDict::new(py);
    shape.set_item(
        "all",
        PyList::new(
            py,
            [
                condition_leaf(py, "controller", "eq", "$source.controller")?,
                condition_leaf(py, "stack_controller", "ne", "$source.controller")?,
            ],
        )?,
    )?;
    Ok(shape)
}

#[pyfunction]
fn native_event_target_price<'py>(
    py: Python<'py>,
    version: i64,
    mana_keys: Vec<String>,
    protected: bool,
) -> PyResult<Bound<'py, PyDict>> {
    let price = PyDict::new(py);
    for key in mana_keys {
        price.set_item(key, 0i64)?;
    }
    price.set_item("GENERIC", if protected { 1i64 } else { 2i64 })?;
    let result = PyDict::new(py);
    result.set_item("op", "counter_unless_pay")?;
    result.set_item("schema_version", version)?;
    result.set_item("stack", "$context.stack")?;
    result.set_item("cost", price)?;
    if protected {
        result.set_item(SCOPE_FIELD, PROTECTED)?;
    }
    Ok(result)
}

#[pyfunction]
fn native_validate_event_target_price(
    effect: &Object<'_>,
    version: i64,
    mana_keys: Vec<String>,
) -> PyResult<bool> {
    let protected = effect.contains(SCOPE_FIELD)?;
    if !integer(&get(effect, "schema_version")?, version)
        || !integer(
            &get(&get(effect, "cost")?, "GENERIC")?,
            if protected { 1 } else { 2 },
        )
        || !effect.eq(native_event_target_price(
            effect.py(),
            version,
            mana_keys,
            protected,
        )?)?
    {
        return Err(PyValueError::new_err(
            "Target announcement payment requires the exact announced stack object and fixed price",
        ));
    }
    Ok(protected)
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn native_protected_target_occurrence<'py>(
    py: Python<'py>,
    stack: &str,
    stack_id: &str,
    stack_controller: &str,
    stack_kind: &str,
    target: &str,
    target_controller: &str,
    logical: Option<&str>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    if [stack, stack_id, stack_controller, target, target_controller]
        .iter()
        .any(|value| value.is_empty())
        || !STACK_KINDS.contains(&stack_kind)
        || logical.is_none() && target != target_controller
        || logical.is_some_and(|identity| {
            !identity
                .rsplit_once('@')
                .is_some_and(|(physical, _)| !physical.is_empty())
        })
    {
        return Ok(None);
    }
    let value = PyDict::new(py);
    value.set_item("schema_version", 2)?;
    value.set_item("stack", stack)?;
    value.set_item("stack_id", stack_id)?;
    value.set_item("stack_controller", stack_controller)?;
    value.set_item("stack_kind", stack_kind)?;
    value.set_item("target", target)?;
    value.set_item("controller", target_controller)?;
    value.set_item(
        "target_kind",
        if logical.is_none() {
            "player"
        } else {
            "permanent"
        },
    )?;
    if let Some(logical) = logical {
        value.set_item("card", target)?;
        value.set_item("card_object_identity", logical)?;
    }
    Ok(Some(value))
}

#[pyfunction]
fn native_protected_target_stack(
    context: &Object<'_>,
    kind: &str,
    actor: &str,
    event: &str,
    reference: &str,
) -> PyResult<String> {
    let invalid = || {
        PyValueError::new_err(
            "Protected target tax lost its exact target or announced stack occurrence",
        )
    };
    let sort = get(context, "target_kind")?;
    let Some(observer) = exact_text(&get(context, "controller")?) else {
        return Err(invalid());
    };
    let Some(caster) = exact_text(&get(context, "stack_controller")?) else {
        return Err(invalid());
    };
    let Some(target) = exact_text(&get(context, "target")?) else {
        return Err(invalid());
    };
    let Some(stack_id) = exact_text(&get(context, "stack_id")?) else {
        return Err(invalid());
    };
    let Some(stack_kind) = exact_text(&get(context, "stack_kind")?) else {
        return Err(invalid());
    };
    let follows_copy = kind == "triggered_ability_copy"
        && exact_text(&get(context, "copied_from_stack")?).is_some();
    let target_matches = if sort.eq("player")? {
        observer == target && !context.contains("card_object_identity")?
    } else if sort.eq("permanent")? {
        get(context, "card")?.eq(&target)?
            && exact_text(&get(context, "card_object_identity")?).is_some_and(|identity| {
                identity
                    .rsplit_once('@')
                    .is_some_and(|(physical, _)| !physical.is_empty())
            })
    } else {
        false
    };
    if !integer(&get(context, "schema_version")?, 2)
        || !get(context, "event")?.eq(event)?
        || !get(context, "stack")?.eq(reference)?
        || !STACK_KINDS.contains(&stack_kind.as_str())
        || caster == observer
        || !target_matches
        || !(kind == "triggered_ability" && observer == actor || follows_copy)
    {
        return Err(invalid());
    }
    Ok(stack_id)
}

#[pyfunction]
fn native_target_announcing_player_damage_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Whenever a Dragon you control becomes the target of a spell or ability an opponent controls, ",
        "this creature deals 3 damage to that player."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_target_announcing_player_damage_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_target_tax_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_target_occurrence_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_protected_target_condition, module)?)?;
    module.add_function(wrap_pyfunction!(native_event_target_price, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_validate_event_target_price,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_protected_target_occurrence,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_protected_target_stack, module)?)?;
    Ok(())
}
