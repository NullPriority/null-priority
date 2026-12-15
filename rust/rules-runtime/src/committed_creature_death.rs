//! Compiled departure results tied to authenticated public controller facts.

use pyo3::PyTypeInfo;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyString, PyTuple};

type Object<'py> = Bound<'py, PyAny>;
const BRANCH: &str = "attacking_death_branch";
const MATCH_BODY: &str = r"draw (?P<draw>a|one|two|three|four|five|six|seven|eight|nine|ten|\d+) (?P<cards>cards?) if (?:it|that creature) was attacking[.] Otherwise, (?P<source>.+?) deals (?P<damage>[1-5]) damage to each opponent[.]";
const MATCH_TRIGGER: &str = r"Whenever another creature you control dies, (?P<body>.+)";
const MATCH_COUNTER_LEAVES: &str = r"each of its controller['’]s opponents draws (?P<draw>a|one|two|three|four|five|six|seven|eight|nine|ten|\d+) (?P<cards>cards?) and gains (?P<life>[1-9][0-9]*) life\.";

fn regex_match<'py>(
    regex: &Object<'py>,
    pattern: &str,
    input: &Object<'py>,
) -> PyResult<Object<'py>> {
    regex.call_method1("fullmatch", (pattern, input, regex.getattr("I")?))
}

fn is_exact<T: PyTypeInfo>(value: &Object<'_>) -> bool {
    value.is_exact_instance_of::<T>()
}

fn field_matches(dict: &Bound<'_, PyDict>, field: &str, expected: &str) -> PyResult<bool> {
    Ok(dict
        .get_item(field)?
        .and_then(|v| v.extract::<String>().ok())
        .as_deref()
        == Some(expected))
}

fn exact_integer(dict: &Bound<'_, PyDict>, field: &str, expected: i64) -> PyResult<bool> {
    Ok(dict.get_item(field)?.is_some_and(|value| {
        is_exact::<PyInt>(&value) && value.extract::<i64>().ok() == Some(expected)
    }))
}

fn exact_bool(dict: &Bound<'_, PyDict>, field: &str, expected: bool) -> PyResult<bool> {
    Ok(dict.get_item(field)?.is_some_and(|value| {
        is_exact::<PyBool>(&value) && value.extract::<bool>().ok() == Some(expected)
    }))
}

fn named_source_body<'py>(
    body: &Object<'py>,
    card_name: &Object<'py>,
    regex: &Object<'py>,
    source_subject: &Object<'py>,
    fixed_number: &Object<'py>,
) -> PyResult<Option<(i64, i64)>> {
    if !card_name.is_truthy()? {
        return Ok(None);
    }
    let parsed = regex_match(regex, MATCH_BODY, body)?;
    if parsed.is_none() {
        return Ok(None);
    }
    let kw = PyDict::new(body.py());
    kw.set_item("card_name", card_name)?;
    if !source_subject
        .call((parsed.get_item("source")?,), Some(&kw))?
        .is_truthy()?
    {
        return Ok(None);
    }
    let draw: i64 = fixed_number.call1((parsed.get_item("draw")?,))?.extract()?;
    let singular = parsed
        .get_item("cards")?
        .extract::<String>()?
        .eq_ignore_ascii_case("card");
    if !(1..=5).contains(&draw) || singular != (draw == 1) {
        return Ok(None);
    }
    let damage = parsed
        .get_item("damage")?
        .extract::<String>()?
        .parse::<i64>()
        .map_err(|_| PyValueError::new_err("Expected a fixed departure damage amount"))?;
    Ok(Some((draw, damage)))
}

#[pyfunction]
fn native_attacking_death_result<'py>(
    body: &Object<'py>,
    card_name: &Object<'py>,
    regex: &Object<'py>,
    source_subject: &Object<'py>,
    fixed_number: &Object<'py>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    named_source_body(body, card_name, regex, source_subject, fixed_number)?
        .map(|(draw, damage)| branch_effect(body.py(), draw, damage))
        .transpose()
}

#[pyfunction]
fn native_attacking_death_binding<'py>(
    line: &Object<'py>,
    card_name: &Object<'py>,
    regex: &Object<'py>,
    source_subject: &Object<'py>,
    fixed_number: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    let parsed = regex_match(regex, MATCH_TRIGGER, line)?;
    if parsed.is_none() {
        return Ok(None);
    }
    let body = parsed.get_item("body")?;
    Ok(named_source_body(&body, card_name, regex, source_subject, fixed_number)?.map(|_| body))
}

#[pyfunction]
fn native_death_opponents_amounts<'py>(
    input: &Object<'py>,
    regex: &Object<'py>,
    fixed_number: &Object<'py>,
) -> PyResult<Option<(Object<'py>, Object<'py>)>> {
    let parsed = regex_match(regex, MATCH_COUNTER_LEAVES, input)?;
    if parsed.is_none() {
        return Ok(None);
    }
    let py = input.py();
    let draw = fixed_number.call1((parsed.get_item("draw")?,))?;
    let singular = parsed
        .get_item("cards")?
        .extract::<String>()?
        .eq_ignore_ascii_case("card");
    if draw.lt(1)? || singular != draw.eq(1)? {
        return Ok(None);
    }
    Ok(Some((
        draw,
        py.get_type::<PyInt>().call1((parsed.get_item("life")?,))?,
    )))
}

#[pyfunction]
fn native_attacking_death_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let terms = [
        condition_leaf(py, "types", "contains_any", PyList::new(py, ["creature"])?)?,
        condition_leaf(py, "previous_controller", "eq", "$source.controller")?,
        condition_leaf(py, "card", "ne", "$source.ref")?,
        condition_leaf(py, "permanent_state_version", "eq", 1)?,
    ];
    let condition = PyDict::new(py);
    condition.set_item("all", PyList::new(py, terms)?)?;
    Ok(condition)
}

fn condition_leaf<'py, T: IntoPyObject<'py>>(
    py: Python<'py>,
    field: &str,
    op: &str,
    value: T,
) -> PyResult<Bound<'py, PyDict>> {
    let term = PyDict::new(py);
    term.set_item("field", field)?;
    term.set_item("op", op)?;
    term.set_item("value", value)?;
    Ok(term)
}

#[pyfunction]
fn native_departure_predicate<'py>(
    py: Python<'py>,
    text: &str,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let result = match text {
        "it had a +1/+1 counter on it" => {
            condition_leaf(py, "counter_names", "contains_any", vec!["+1/+1"])?
        }
        "it had a counter on it" | "it had one or more counters on it" => {
            condition_leaf(py, "counter_names", "truthy", true)?
        }
        "its power was 3 or greater" => condition_leaf(py, "power", "gte", 3)?,
        _ => return Ok(None),
    };
    Ok(Some(result))
}

fn branch_effect(py: Python<'_>, draw: i64, damage: i64) -> PyResult<Bound<'_, PyDict>> {
    let otherwise = PyDict::new(py);
    otherwise.set_item("op", "damage_each_opponent")?;
    otherwise.set_item("source", "$source")?;
    otherwise.set_item("amount", damage)?;
    let branch = PyDict::new(py);
    branch.set_item("schema_version", 1)?;
    branch.set_item("otherwise", otherwise)?;
    let result = PyDict::new(py);
    result.set_item("op", "draw")?;
    result.set_item("player", "$controller")?;
    result.set_item("count", draw)?;
    result.set_item("private", true)?;
    result.set_item(BRANCH, branch)?;
    Ok(result)
}

#[pyfunction]
fn native_attacking_death_damage<'py>(raw: &Object<'py>) -> PyResult<Option<Bound<'py, PyDict>>> {
    let Ok(effect) = raw.cast::<PyDict>() else {
        return Ok(None);
    };
    let branch = effect.get_item(BRANCH)?;
    let Some(branch) = branch.as_ref().and_then(|row| row.cast::<PyDict>().ok()) else {
        return Ok(None);
    };
    let damage = branch.get_item("otherwise")?;
    let Some(damage) = damage.as_ref().and_then(|row| row.cast::<PyDict>().ok()) else {
        return Ok(None);
    };
    let (Some(draw), Some(amount)) = (
        positive_fixed(effect, "count")?,
        positive_fixed(damage, "amount")?,
    ) else {
        return Ok(None);
    };
    if draw > 5
        || amount > 5
        || !exact_bool(effect, "private", true)?
        || !exact_integer(branch, "schema_version", 1)?
        || !raw.eq(branch_effect(raw.py(), draw, amount)?)?
    {
        return Ok(None);
    }
    Ok(Some(damage.clone()))
}

fn positive_fixed(dict: &Bound<'_, PyDict>, key: &str) -> PyResult<Option<i64>> {
    Ok(dict
        .get_item(key)?
        .filter(is_exact::<PyInt>)
        .and_then(|value| value.extract::<i64>().ok())
        .filter(|value| *value > 0))
}

#[pyfunction]
fn native_death_opponent_effects<'py>(
    draw: &Object<'py>,
    life: &Object<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    if !is_exact::<PyInt>(draw) || !is_exact::<PyInt>(life) || draw.le(0)? || life.le(0)? {
        return Err(PyValueError::new_err(
            "Death-controller opponents require positive fixed draw and life amounts",
        ));
    }
    let py = draw.py();
    let drawing = PyDict::new(py);
    drawing.set_item("op", "draw_each_player")?;
    drawing.set_item("players", player_set(py)?)?;
    drawing.set_item("count", draw)?;
    drawing.set_item("private", true)?;
    let gain = PyDict::new(py);
    gain.set_item("op", "life")?;
    gain.set_item("players", player_set(py)?)?;
    gain.set_item("delta", life)?;
    PyTuple::new(py, [drawing, gain])
}

fn player_set(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let players = PyDict::new(py);
    players.set_item("kind", "death_controller_opponents")?;
    players.set_item("schema_version", 1)?;
    Ok(players)
}

#[pyfunction]
fn native_death_counter_condition<'py>(
    raw: &Object<'py>,
) -> PyResult<Option<Bound<'py, PyString>>> {
    let Ok(object) = raw.cast::<PyDict>() else {
        return Ok(None);
    };
    if object.len() != 1 {
        return Ok(None);
    }
    let terms = object.get_item("all")?;
    let Some(terms) = terms.as_ref().and_then(|value| value.cast::<PyList>().ok()) else {
        return Ok(None);
    };
    if terms.len() != 2 {
        return Ok(None);
    }
    let creature = condition_leaf(
        raw.py(),
        "types",
        "contains_any",
        PyList::new(raw.py(), ["creature"])?,
    )?;
    if !terms.get_item(0)?.eq(creature)? {
        return Ok(None);
    }
    let term = terms.get_item(1)?;
    let Ok(counter) = term.cast::<PyDict>() else {
        return Ok(None);
    };
    if counter.len() != 3
        || !field_matches(counter, "field", "counter_names")?
        || !field_matches(counter, "op", "contains_any")?
    {
        return Ok(None);
    }
    let values = counter.get_item("value")?;
    let Some(names) = values
        .as_ref()
        .and_then(|value| value.cast::<PyList>().ok())
    else {
        return Ok(None);
    };
    if names.len() != 1 {
        return Ok(None);
    }
    let name = names.get_item(0)?;
    if !is_exact::<PyString>(&name) || name.extract::<String>()?.trim().is_empty() {
        return Ok(None);
    }
    Ok(Some(name.cast_into::<PyString>()?))
}

#[pyfunction]
fn native_death_opponent_operation<'py>(raw: &Object<'py>) -> PyResult<Option<String>> {
    let Ok(effect) = raw.cast::<PyDict>() else {
        return Ok(None);
    };
    let players = effect.get_item("players")?;
    let Some(players) = players.as_ref().and_then(|raw| raw.cast::<PyDict>().ok()) else {
        return Ok(None);
    };
    if !field_matches(players, "kind", "death_controller_opponents")? {
        return Ok(None);
    }
    let operation = effect
        .get_item("op")?
        .and_then(|value| value.extract::<String>().ok());
    let Some(operation) = operation else {
        return Err(PyValueError::new_err(
            "Death-controller opponents require an ordered draw and life result",
        ));
    };
    let one = 1i64.into_pyobject(raw.py())?;
    let get = |key| -> PyResult<Object<'py>> {
        Ok(effect
            .get_item(key)?
            .unwrap_or(raw.py().None().into_bound(raw.py())))
    };
    let expected = match operation.as_str() {
        "draw_each_player" => {
            if !exact_bool(effect, "private", true)? {
                return Err(PyValueError::new_err(
                    "Death-controller opponents draw in private",
                ));
            }
            native_death_opponent_effects(&get("count")?, one.as_any())?.get_item(0)?
        }
        "life" => native_death_opponent_effects(one.as_any(), &get("delta")?)?.get_item(1)?,
        _ => {
            return Err(PyValueError::new_err(
                "Death-controller opponents require an ordered draw and life result",
            ));
        }
    };
    if !exact_integer(players, "schema_version", 1)? || !raw.eq(expected)? {
        return Err(PyValueError::new_err(
            "Death-controller opponents have a closed result shape",
        ));
    }
    Ok(Some(operation))
}

fn sequence_contains(raw: &Object<'_>, item: &str) -> PyResult<bool> {
    if let Ok(sequence) = raw.cast::<PyTuple>() {
        sequence.contains(item)
    } else if let Ok(sequence) = raw.cast::<PyList>() {
        sequence.contains(item)
    } else {
        Ok(false)
    }
}

fn context_matches(context: &Bound<'_, PyDict>) -> PyResult<bool> {
    Ok(field_matches(context, "event", "creature.dies")?
        && field_matches(context, "from", "battlefield")?
        && field_matches(context, "to", "graveyard")?)
}

fn context_text(context: &Bound<'_, PyDict>, key: &str) -> PyResult<Option<String>> {
    Ok(context
        .get_item(key)?
        .filter(is_exact::<PyString>)
        .and_then(|value| value.extract::<String>().ok())
        .filter(|value| !value.is_empty()))
}

#[pyfunction]
fn native_death_opponent_controller(context: &Bound<'_, PyDict>) -> PyResult<Option<String>> {
    let present = match context.get_item("counter_names")? {
        Some(values) => {
            values.cast::<PyList>().is_ok_and(|names| !names.is_empty())
                || values
                    .cast::<PyTuple>()
                    .is_ok_and(|names| !names.is_empty())
        }
        None => false,
    };
    if context_matches(context)? && present {
        context_text(context, "previous_controller")
    } else {
        Ok(None)
    }
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn native_sealed_death_branch(
    context: &Bound<'_, PyDict>,
    kind: &str,
    controller: &str,
    source_identity: &str,
    source_ref: &str,
    source_zone: &str,
    source_physical: &str,
    source_logical: &str,
) -> PyResult<bool> {
    let subject = context_text(context, "card_object_identity")?;
    let previous = context_text(context, "previous_controller")?;
    let valid_origin = (kind == "triggered_ability" && previous.as_deref() == Some(controller))
        || (kind == "triggered_ability_copy"
            && previous.is_some()
            && context_text(context, "copied_from_stack")?.is_some());
    let types = context.get_item("types")?;
    let typed_creature = match &types {
        Some(value) => sequence_contains(value, "creature")?,
        None => false,
    };
    let valid_source = !source_logical.is_empty()
        && source_zone == "battlefield"
        && source_physical == source_identity
        && source_logical
            .rsplit_once('@')
            .is_some_and(|(physical, _)| physical == source_physical)
        && (context.get_item("source_logical_object_id")?.is_none()
            || field_matches(context, "source_logical_object_id", source_logical)?);
    let attacking = context.get_item("permanent_state_attacking")?;
    if !context_matches(context)?
        || !typed_creature
        || !valid_origin
        || !valid_source
        || !context_text(context, "card")?.is_some_and(|value| value != source_ref)
        || !subject.is_some_and(|value| {
            value != source_logical
                && value
                    .rsplit_once('@')
                    .is_some_and(|(physical, _)| !physical.is_empty())
        })
        || !exact_integer(context, "permanent_state_version", 1)?
        || attacking
            .as_ref()
            .is_none_or(|value| !is_exact::<PyBool>(value))
    {
        return Err(PyValueError::new_err(
            "Attacking death branch lost the sealed other-creature battlefield departure",
        ));
    }
    attacking.expect("validated exact boolean").extract()
}

#[pyfunction]
fn native_equipped_death_counter_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Whenever a creature dies, put a +1/+1 counter on equipped creature. ",
        "If equipped creature is a Vampire, put two +1/+1 counters on it instead."
    ))
}

#[pyfunction]
fn native_equipped_death_counter_count(subtypes: Vec<String>) -> u8 {
    if subtypes.iter().any(|kind| kind == "vampire") {
        2
    } else {
        1
    }
}

#[pyfunction]
fn is_equipped_death_shared_type_reveal_text(text: &str) -> bool {
    text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(concat!(
        "Whenever equipped creature dies, you may reveal cards from the top of your library ",
        "until you reveal a creature card that shares a creature type with it. ",
        "Put that card into your hand and the rest on the bottom of your library in a random order."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_departure_predicate, module)?)?;
    module.add_function(wrap_pyfunction!(
        is_equipped_death_shared_type_reveal_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_attacking_death_result, module)?)?;
    module.add_function(wrap_pyfunction!(native_attacking_death_binding, module)?)?;
    module.add_function(wrap_pyfunction!(native_death_opponents_amounts, module)?)?;
    module.add_function(wrap_pyfunction!(native_attacking_death_condition, module)?)?;
    module.add_function(wrap_pyfunction!(native_attacking_death_damage, module)?)?;
    module.add_function(wrap_pyfunction!(native_death_opponent_effects, module)?)?;
    module.add_function(wrap_pyfunction!(native_death_counter_condition, module)?)?;
    module.add_function(wrap_pyfunction!(native_death_opponent_operation, module)?)?;
    module.add_function(wrap_pyfunction!(native_death_opponent_controller, module)?)?;
    module.add_function(wrap_pyfunction!(native_sealed_death_branch, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_equipped_death_counter_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_equipped_death_counter_count,
        module
    )?)?;
    Ok(())
}
