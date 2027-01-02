//! Native C10 card-family schemas and admission checks. Host mutation remains in Python.
use np_python_bridge::python_scalar_bridge::{Value, get, map, sequence, values};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyModule, PyString, PyTuple};

const LIFE_OP: &str = "repeat_player_turn_life_change";
const LIFE_CAP: &str = "life.result.target_or_controller_actual_turn_change";
const LIFE_MECHANIC: &str = "target-or-controller-turn-life-repeat";

fn frozen<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    value
        .py()
        .import("quorune.replacement.immutable")?
        .getattr("FrozenMap")?
        .call1((value,))
}
fn same_map(a: &Value<'_>, b: &Value<'_>) -> PyResult<bool> {
    frozen(a)?.eq(frozen(b)?)
}
fn contains(items: &Value<'_>, needle: &str) -> PyResult<bool> {
    items.contains(needle)
}
fn field_eq(value: &Value<'_>, key: &str, expected: &str) -> PyResult<bool> {
    Ok(map(value)? && get(value, key)?.eq(expected)?)
}

#[pyfunction]
fn native_port_c10_life_target(py: Python<'_>) -> PyResult<Py<PyDict>> {
    let out = PyDict::new(py);
    out.set_item("zones", vec!["player"])?;
    out.set_item("categories", vec!["player"])?;
    out.set_item("player_relation", "opponent")?;
    out.set_item("count", 1)?;
    Ok(out.unbind())
}

#[pyfunction]
fn native_port_c10_life_effect(py: Python<'_>, mode: &str) -> PyResult<Py<PyDict>> {
    let out = PyDict::new(py);
    out.set_item("op", LIFE_OP)?;
    out.set_item("schema_version", 1)?;
    out.set_item("mode", mode)?;
    out.set_item(
        "player",
        if mode == "lost" {
            "$target.0"
        } else {
            "$controller"
        },
    )?;
    Ok(out.unbind())
}

#[pyfunction]
fn native_port_c10_life_node(
    effects: &Value<'_>,
    schema: &Value<'_>,
    mechanics: &Value<'_>,
) -> PyResult<u8> {
    if !sequence(effects) || effects.len()? != 1 || !contains(mechanics, LIFE_MECHANIC)? {
        return Ok(0);
    }
    let effect = effects.get_item(0)?;
    if !map(&effect)? {
        return Ok(0);
    }
    let mode = get(&effect, "mode")?;
    let mode = if mode.eq("lost")? {
        "lost"
    } else if mode.eq("gained")? {
        "gained"
    } else {
        return Ok(0);
    };
    let expected = native_port_c10_life_effect(effects.py(), mode)?
        .into_bound(effects.py())
        .into_any();
    if !same_map(&effect, &expected)? {
        return Ok(0);
    }
    let expected_schema = if mode == "lost" {
        native_port_c10_life_target(effects.py())?
            .into_bound(effects.py())
            .into_any()
    } else {
        PyDict::new(effects.py()).into_any()
    };
    let actual_schema = if !schema.is_truthy()? {
        PyDict::new(effects.py()).into_any()
    } else {
        schema.clone()
    };
    if !map(&actual_schema)? || !same_map(&actual_schema, &expected_schema)? {
        return Ok(0);
    }
    Ok(if mode == "lost" { 1 } else { 2 })
}

fn has_nested(value: &Value<'_>, key: &str, marker: &str) -> PyResult<bool> {
    if map(value)? {
        if field_eq(value, key, marker)? {
            return Ok(true);
        }
        for v in value.call_method0("values")?.try_iter()? {
            if has_nested(&v?, key, marker)? {
                return Ok(true);
            }
        }
    } else if sequence(value) {
        for v in value.try_iter()? {
            if has_nested(&v?, key, marker)? {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

#[pyfunction]
fn native_port_c10_nested_marker(value: &Value<'_>, key: &str, marker: &str) -> PyResult<bool> {
    has_nested(value, key, marker)
}

#[pyfunction]
fn native_port_c10_life_rows(events: &Value<'_>) -> PyResult<Option<Vec<(String, i64)>>> {
    let mut rows = Vec::new();
    for event in events.try_iter()? {
        let event = event?;
        let target = event.getattr("target")?;
        let amount = event.getattr("amount")?;
        if !target.is_exact_instance_of::<PyString>()
            || !target.is_truthy()?
            || !amount.is_exact_instance_of::<PyInt>()
        {
            return Ok(None);
        }
        let amount: i64 = amount.extract()?;
        if amount < 0 {
            return Ok(None);
        }
        rows.push((target.extract()?, amount));
    }
    Ok(Some(rows))
}

#[pyfunction]
fn native_port_c10_life_parent(program: &Value<'_>) -> PyResult<i8> {
    let deps = program.getattr("capability_dependencies")?;
    let schema = program.getattr("target_schema")?;
    let effects = program.getattr("effects")?;
    let handlers = program.getattr("handlers")?;
    if !contains(&deps, LIFE_CAP)?
        && !has_nested(&effects, "op", LIFE_OP)?
        && !has_nested(&schema, "op", LIFE_OP)?
        && !has_nested(&handlers, "op", LIFE_OP)?
    {
        return Ok(0);
    }
    let py = program.py();
    let expected = PyDict::new(py);
    let first = PyDict::new(py);
    first.set_item("field", "player")?;
    first.set_item("op", "eq")?;
    first.set_item("value", "$source.controller")?;
    let second = PyDict::new(py);
    second.set_item("field", "step")?;
    second.set_item("op", "eq")?;
    second.set_item("value", "end_step")?;
    expected.set_item("all", vec![first, second])?;
    let condition = program.getattr("event_condition")?;
    if !program.getattr("event")?.eq("step.begin")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program
            .getattr("ability_id")?
            .extract::<String>()?
            .starts_with("trigger:")
        || !map(&condition)?
        || !same_map(&condition, &expected.into_any())?
        || effects.is_truthy()?
        || handlers.is_truthy()?
        || !program.getattr("cost_schema")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || !map(&schema)?
    {
        return Ok(-1);
    }
    let modes = get(&schema, "modes")?;
    if !map(&modes)? {
        return Ok(-1);
    }
    let names = values(&modes)?
        .into_iter()
        .map(|x| x.extract::<String>())
        .collect::<PyResult<Vec<_>>>()?;
    if names.len() != 2 || names[0] != "mode_1" || names[1] != "mode_2" {
        return Ok(-1);
    }
    for (name, expected_mode) in [("mode_1", 1_u8), ("mode_2", 2_u8)] {
        let branch = get(&modes, name)?;
        if !map(&branch)? {
            return Ok(-1);
        }
        let branch_effects = get(&branch, "effects")?;
        let mechanics = get(&branch, "mechanics")?;
        let groups = get(&branch, "groups")?;
        let groups = if !branch.contains("groups")? {
            PyTuple::empty(py).into_any()
        } else {
            groups
        };
        if !sequence(&groups) {
            return Ok(-1);
        }
        let branch_schema = if expected_mode == 1 {
            if groups.len()? != 1 {
                return Ok(-1);
            }
            let group = groups.get_item(0)?;
            if !map(&group)? || !get(&group, "id")?.eq("mode_1_target_1")? {
                return Ok(-1);
            }
            let d = py.import("builtins")?.getattr("dict")?.call1((&group,))?;
            d.del_item("id")?;
            d
        } else {
            if groups.len()? != 0 {
                return Ok(-1);
            }
            py.None().into_bound(py)
        };
        if native_port_c10_life_node(&branch_effects, &branch_schema, &mechanics)? != expected_mode
        {
            return Ok(-1);
        }
    }
    Ok(1)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_port_c10_life_target, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_life_effect, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_life_node, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_nested_marker, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_life_parent, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_life_rows, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_plot_effect, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_plot_node, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_plot_parent, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_plot_intent, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_plot_choice_start, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_port_c10_plot_choice_answer,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_plot_row_identity, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_port_c10_plot_eligible_order,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_pirate_schema, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_pirate_effect, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_pirate_node, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_pirate_parent, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_pirate_target, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_pirate_rows, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_dragon_query, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_port_c10_dragon_query_valid,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_dragon_effects, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_dragon_node, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_dragon_parent, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_port_c10_dragon_attack_facts,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_dragon_condition, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_eminence_metadata, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_port_c10_eminence_descriptor,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_eminence_parent, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_eminence_header, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_eminence_source, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_life_selection, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_port_c10_life_history_current,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_life_resolved, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_dragon_binding, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_dragon_draw, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_plot_live_item, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_plot_live_card, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_plot_did_exile, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_life_template, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_plot_template, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_pirate_template, module)?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_dragon_template, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_port_c10_eminence_component,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_port_c10_pirate_qualifies, module)?)?;
    Ok(())
}

const PLOT_OP: &str = "optional_hand_nonland_plot_three";
const PLOT_CAP: &str = "casting.lifecycle.optional_hand_plot_mana_value_three";
const PLOT_MECHANIC: &str = "optional-hand-nonland-plot-three";

#[pyfunction]
fn native_port_c10_plot_effect(py: Python<'_>) -> PyResult<Py<PyDict>> {
    let out = PyDict::new(py);
    out.set_item("op", PLOT_OP)?;
    out.set_item("schema_version", 1)?;
    out.set_item("player", "$controller")?;
    Ok(out.unbind())
}

#[pyfunction]
fn native_port_c10_plot_node(
    effects: &Value<'_>,
    schema: &Value<'_>,
    mechanics: &Value<'_>,
) -> PyResult<bool> {
    if !schema.is_none()
        || !contains(mechanics, PLOT_MECHANIC)?
        || !sequence(effects)
        || effects.len()? != 1
    {
        return Ok(false);
    }
    let item = effects.get_item(0)?;
    let expected = native_port_c10_plot_effect(effects.py())?
        .into_bound(effects.py())
        .into_any();
    Ok(map(&item)? && same_map(&item, &expected)?)
}

#[pyfunction]
fn native_port_c10_plot_parent(program: &Value<'_>) -> PyResult<i8> {
    let effects = program.getattr("effects")?;
    let mut marked = false;
    for effect in effects.try_iter()? {
        if get(&effect?, "op")?.eq(PLOT_OP)? {
            marked = true;
            break;
        }
    }
    if !contains(&program.getattr("capability_dependencies")?, PLOT_CAP)? && !marked {
        return Ok(0);
    }
    if !native_port_c10_plot_node(
        &effects,
        &program.getattr("target_schema")?,
        &program.getattr("coverage")?,
    )? || !program.getattr("event")?.eq("permanent.enter.self")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program
            .getattr("ability_id")?
            .extract::<String>()?
            .starts_with("trigger:")
        || !program.getattr("event_condition")?.is_none()
        || program.getattr("handlers")?.is_truthy()?
        || !program.getattr("cost_schema")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
    {
        return Ok(-1);
    }
    Ok(1)
}

#[pyfunction]
fn native_port_c10_plot_intent(value: &Value<'_>) -> PyResult<bool> {
    if !map(value)?
        || !np_python_bridge::python_scalar_bridge::exact_fields(
            value,
            &["actor", "stack_ref", "ref", "logical_object_id"],
        )?
    {
        return Ok(false);
    }
    for key in ["actor", "stack_ref", "ref", "logical_object_id"] {
        let part = get(value, key)?;
        if !part.is_exact_instance_of::<PyString>() || !part.is_truthy()? {
            return Ok(false);
        }
    }
    Ok(true)
}

#[pyfunction]
fn native_port_c10_plot_choice_start(
    effect: &Value<'_>,
    actor: &str,
    controller: &str,
) -> PyResult<bool> {
    use np_python_bridge::python_scalar_bridge::{exact_fields, exact_int};
    Ok(actor == controller
        && map(effect)?
        && exact_fields(effect, &["op", "schema_version", "player"])?
        && get(effect, "op")?.eq(PLOT_OP)?
        && exact_int(&get(effect, "schema_version")?, 1)?
        && get(effect, "player")?.eq(actor)?)
}

#[pyfunction]
fn native_port_c10_plot_choice_answer(
    effect: &Value<'_>,
    response: &Value<'_>,
    stack_ref: &str,
) -> PyResult<Option<Vec<String>>> {
    use np_python_bridge::python_scalar_bridge::exact_fields;
    if !map(effect)?
        || !exact_fields(
            effect,
            &["op", "schema_version", "player", "_hand", "_stack_ref"],
        )?
        || !get(effect, "_stack_ref")?.eq(stack_ref)?
        || !map(response)?
    {
        return Ok(None);
    }
    for key in response.try_iter()? {
        let key = key?;
        if !key.eq("action")?
            && !key.eq("action_id")?
            && !key.eq("choice_schema")?
            && !key.eq("cards")?
        {
            return Ok(None);
        }
    }
    let refs = get(response, "cards")?;
    if !sequence(&refs) || refs.len()? > 1 {
        return Ok(None);
    }
    let mut output = Vec::new();
    for value in refs.try_iter()? {
        let value = value?;
        if !value.is_exact_instance_of::<PyString>() {
            return Ok(None);
        }
        output.push(value.extract()?)
    }
    Ok(Some(output))
}

#[pyfunction]
fn native_port_c10_plot_row_identity(
    row: &Value<'_>,
    actor: &str,
    ref_id: &str,
    expected: &Value<'_>,
) -> PyResult<bool> {
    if row.is_none() || !map(expected)? {
        return Ok(false);
    }
    Ok(row.getattr("owner")?.eq(actor)?
        && get(expected, ref_id)?.eq(row.getattr("logical_object_id")?)?)
}

#[pyfunction]
fn native_port_c10_plot_eligible_order(
    rows: &Value<'_>,
    predicate: &Value<'_>,
) -> PyResult<Vec<usize>> {
    let mut selected = Vec::new();
    for (index, row) in rows.try_iter()?.enumerate() {
        let row = row?;
        let types = row.getattr("types")?;
        let list = row
            .py()
            .import("builtins")?
            .getattr("list")?
            .call1((types,))?;
        let amount = row
            .py()
            .import("builtins")?
            .getattr("float")?
            .call1((row.getattr("mana_value")?,))?;
        if predicate
            .call1((list, amount, row.getattr("physical_card")?))?
            .is_truthy()?
        {
            selected.push((row.getattr("ref")?.extract::<String>()?, index));
        }
    }
    selected.sort_by(|a, b| a.0.cmp(&b.0));
    Ok(selected.into_iter().map(|(_, index)| index).collect())
}

const PIRATE_CAP: &str = "target.controller.distinct_pirate_combat_damage_three";
const PIRATE_MECHANIC: &str = "target-controller-three-distinct-pirate-damage";
const PIRATE_PREDICATE: &str = "controller_three_pirate_damage_v1";

#[pyfunction]
fn native_port_c10_pirate_schema(py: Python<'_>) -> PyResult<Py<PyDict>> {
    let d = PyDict::new(py);
    d.set_item("zones", vec!["battlefield"])?;
    d.set_item("categories", vec!["permanent"])?;
    d.set_item("types_none", vec!["land"])?;
    d.set_item("predicate", PIRATE_PREDICATE)?;
    d.set_item("count", 1)?;
    Ok(d.unbind())
}
#[pyfunction]
fn native_port_c10_pirate_effect(py: Python<'_>) -> PyResult<Py<PyDict>> {
    let d = PyDict::new(py);
    d.set_item("op", "gain_control")?;
    d.set_item("card", "$target.0")?;
    d.set_item("controller", "$controller")?;
    d.set_item("duration", "zone_object")?;
    d.set_item("source", "$source")?;
    Ok(d.unbind())
}
#[pyfunction]
fn native_port_c10_pirate_node(
    effects: &Value<'_>,
    schema: &Value<'_>,
    mechanics: &Value<'_>,
) -> PyResult<bool> {
    if !contains(mechanics, PIRATE_MECHANIC)? || !sequence(effects) || effects.len()? != 1 {
        return Ok(false);
    }
    let effect = effects.get_item(0)?;
    let py = effects.py();
    let expected = native_port_c10_pirate_effect(py)?.into_bound(py).into_any();
    let target = native_port_c10_pirate_schema(py)?.into_bound(py).into_any();
    let actual = if !schema.is_truthy()? {
        PyDict::new(py).into_any()
    } else {
        schema.clone()
    };
    Ok(map(&effect)?
        && map(&actual)?
        && same_map(&effect, &expected)?
        && same_map(&actual, &target)?)
}
#[pyfunction]
fn native_port_c10_pirate_parent(program: &Value<'_>) -> PyResult<i8> {
    let effects = program.getattr("effects")?;
    let schema = program.getattr("target_schema")?;
    let handlers = program.getattr("handlers")?;
    if !contains(&program.getattr("capability_dependencies")?, PIRATE_CAP)?
        && !has_nested(&effects, "predicate", PIRATE_PREDICATE)?
        && !has_nested(&schema, "predicate", PIRATE_PREDICATE)?
        && !has_nested(&handlers, "predicate", PIRATE_PREDICATE)?
    {
        return Ok(0);
    }
    let py = program.py();
    let expected = PyDict::new(py);
    let first = PyDict::new(py);
    let second = PyDict::new(py);
    first.set_item("field", "player")?;
    first.set_item("op", "eq")?;
    first.set_item("value", "$source.controller")?;
    second.set_item("field", "step")?;
    second.set_item("op", "eq")?;
    second.set_item("value", "end_step")?;
    expected.set_item("all", vec![first, second])?;
    let condition = program.getattr("event_condition")?;
    if !native_port_c10_pirate_node(&effects, &schema, &program.getattr("coverage")?)?
        || !program.getattr("event")?.eq("step.begin")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program
            .getattr("ability_id")?
            .extract::<String>()?
            .starts_with("trigger:")
        || !map(&condition)?
        || !same_map(&condition, &expected.into_any())?
        || handlers.is_truthy()?
        || !program.getattr("cost_schema")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
    {
        return Ok(-1);
    }
    Ok(1)
}
#[pyfunction]
fn native_port_c10_pirate_target(
    row: &Value<'_>,
    history: &Value<'_>,
    turn: &Value<'_>,
    active: &Value<'_>,
) -> PyResult<Option<String>> {
    if !map(row)?
        || !get(row, "zone")?.eq("battlefield")?
        || !get(row, "category")?.eq("permanent")?
    {
        return Ok(None);
    }
    let player = get(row, "controller")?;
    if !player.is_exact_instance_of::<PyString>() || !active.contains(&player)? || history.is_none()
    {
        return Ok(None);
    }
    let schema = history.getattr("schema_version")?;
    if !np_python_bridge::python_scalar_bridge::exact_int(&schema, 1)?
        || !history.getattr("turn_sequence")?.eq(turn)?
    {
        return Ok(None);
    }
    Ok(Some(player.extract()?))
}
#[pyfunction]
fn native_port_c10_pirate_rows(
    events: &Value<'_>,
    combat_marker: &str,
) -> PyResult<Option<Vec<(String, String, bool, bool, i64)>>> {
    let mut rows = Vec::new();
    for event in events.try_iter()? {
        let event = event?;
        let target = event.getattr("target")?;
        let amount = event.getattr("amount")?;
        if !target.is_exact_instance_of::<PyString>()
            || !target.is_truthy()?
            || !amount.is_exact_instance_of::<PyInt>()
        {
            return Ok(None);
        }
        let amount: i64 = amount.extract()?;
        if amount < 0 {
            return Ok(None);
        }
        let identity = event.getattr("object_incarnation")?;
        let identity = if identity.is_truthy()? {
            identity.extract()?
        } else {
            String::new()
        };
        let types = event.getattr("types")?;
        rows.push((
            target.extract()?,
            identity,
            types.contains(combat_marker)?,
            types.contains("pirate")?,
            amount,
        ));
    }
    Ok(Some(rows))
}

const DRAGON_CAP: &str = "trigger.attack_batch.dragon_draw_and_permanent_hand_entry";
const DRAGON_MECHANIC: &str = "dragon-attack-batch-draw-permanent-entry";
const DRAGON_OP: &str = "draw_declared_dragon_attack_count";
const DRAGON_QUERY: &str = "dragon_attack_optional_hand_permanent_v1";

#[pyfunction]
fn native_port_c10_dragon_query(py: Python<'_>) -> PyResult<Py<PyDict>> {
    let d = PyDict::new(py);
    d.set_item("kind", DRAGON_QUERY)?;
    d.set_item("schema_version", 1)?;
    Ok(d.unbind())
}
#[pyfunction]
fn native_port_c10_dragon_query_valid(value: &Value<'_>) -> PyResult<bool> {
    let expected = native_port_c10_dragon_query(value.py())?
        .into_bound(value.py())
        .into_any();
    Ok(map(value)?
        && np_python_bridge::python_scalar_bridge::exact_int(&get(value, "schema_version")?, 1)?
        && same_map(value, &expected)?)
}
#[pyfunction]
fn native_port_c10_dragon_effects(py: Python<'_>) -> PyResult<Py<PyTuple>> {
    let first = PyDict::new(py);
    first.set_item("op", DRAGON_OP)?;
    first.set_item("schema_version", 1)?;
    first.set_item("player", "$controller")?;
    let second = PyDict::new(py);
    second.set_item("op", "put_card_from_hand")?;
    second.set_item("player", "$controller")?;
    second.set_item("query", native_port_c10_dragon_query(py)?)?;
    second.set_item("tapped", false)?;
    Ok(PyTuple::new(py, [first, second])?.unbind())
}
#[pyfunction]
fn native_port_c10_dragon_node(
    effects: &Value<'_>,
    schema: &Value<'_>,
    mechanics: &Value<'_>,
) -> PyResult<bool> {
    if !schema.is_none()
        || !contains(mechanics, DRAGON_MECHANIC)?
        || !sequence(effects)
        || effects.len()? != 2
    {
        return Ok(false);
    }
    let expected = native_port_c10_dragon_effects(effects.py())?.into_bound(effects.py());
    for index in 0..2 {
        let actual = effects.get_item(index)?;
        let wanted = expected.get_item(index)?;
        if !map(&actual)? || !same_map(&actual, &wanted)? {
            return Ok(false);
        }
    }
    Ok(true)
}
#[pyfunction]
fn native_port_c10_dragon_parent(
    program: &Value<'_>,
    expected_condition: &Value<'_>,
) -> PyResult<i8> {
    let effects = program.getattr("effects")?;
    let handlers = program.getattr("handlers")?;
    let schema = program.getattr("target_schema")?;
    if !contains(&program.getattr("capability_dependencies")?, DRAGON_CAP)?
        && !has_nested(&effects, "op", DRAGON_OP)?
        && !has_nested(&effects, "kind", DRAGON_QUERY)?
        && !has_nested(&handlers, "op", DRAGON_OP)?
        && !has_nested(&handlers, "kind", DRAGON_QUERY)?
        && !has_nested(&schema, "op", DRAGON_OP)?
        && !has_nested(&schema, "kind", DRAGON_QUERY)?
    {
        return Ok(0);
    }
    let coverage = program.getattr("coverage")?;
    let condition = program.getattr("event_condition")?;
    if !native_port_c10_dragon_node(&effects, &schema, &coverage)?
        || !program.getattr("event")?.eq("creature.attacks")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program
            .getattr("ability_id")?
            .extract::<String>()?
            .starts_with("trigger:")
        || handlers.is_truthy()?
        || !program.getattr("cost_schema")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || !contains(&coverage, "one_or_more_event_batch")?
        || !contains(&coverage, "current_ability_fragment_required")?
        || !map(&condition)?
        || !same_map(&condition, expected_condition)?
    {
        return Ok(-1);
    }
    Ok(1)
}
#[pyfunction]
fn native_port_c10_dragon_attack_facts(
    context: &Value<'_>,
    rows: &Value<'_>,
    event: &Value<'_>,
    prefix: &str,
) -> PyResult<Option<Vec<(String, String, Vec<String>)>>> {
    use std::collections::{BTreeMap, BTreeSet};
    if !event
        .getattr("transition_id")?
        .eq(get(context, "event_id")?)?
        || !event
            .getattr("active_player")?
            .eq(get(context, "controller")?)?
    {
        return Ok(None);
    }
    let mut participants = BTreeMap::new();
    for p in event.getattr("participants")?.try_iter()? {
        let p = p?;
        participants.insert(
            p.getattr("object_id")?.extract::<String>()?,
            (
                p.getattr("reference")?.extract::<String>()?,
                p.getattr("logical_object_id")?.extract::<String>()?,
            ),
        );
    }
    let mut declared = BTreeSet::new();
    for a in event.getattr("assignments")?.try_iter()? {
        let oid = a?.getattr("attacker_object_id")?.extract::<String>()?;
        let Some(identity) = participants.get(&oid) else {
            return Ok(None);
        };
        declared.insert(identity.clone());
    }
    let mut sealed = BTreeSet::new();
    let mut facts = Vec::new();
    for row in rows.try_iter()? {
        let row = row?;
        let reference = row.get_item("reference")?.extract::<String>()?;
        let identity = row.get_item("logical_object_id")?.extract::<String>()?;
        sealed.insert((reference, identity.clone()));
        let subtypes = row
            .get_item("characteristics")?
            .get_item(format!("{prefix}subtypes"))?
            .extract::<Vec<String>>()?;
        facts.push((
            row.get_item("controller")?.extract::<String>()?,
            identity,
            subtypes,
        ));
    }
    if sealed != declared {
        return Ok(None);
    }
    Ok(Some(facts))
}

#[pyfunction]
fn native_port_c10_dragon_condition(
    py: Python<'_>,
    field: &str,
    spec: &Value<'_>,
) -> PyResult<Py<PyDict>> {
    let first = PyDict::new(py);
    first.set_item("field", "controller")?;
    first.set_item("op", "eq")?;
    first.set_item("value", "$source.controller")?;
    let second = PyDict::new(py);
    second.set_item("field", field)?;
    second.set_item("op", "gte")?;
    second.set_item("value", 1)?;
    second.set_item("attack_batch", spec)?;
    let out = PyDict::new(py);
    out.set_item("all", vec![first, second])?;
    Ok(out.unbind())
}

const EMINENCE_CAP: &str = "casting.cost.command_or_battlefield_other_subtype_reduction";
const EMINENCE_EVENT: &str = "cast.cost.modify";
fn eminence_handler(subtype: &str) -> String {
    format!("modification.cast-cost.command-or-battlefield-{subtype}.v1")
}
#[pyfunction]
fn native_port_c10_eminence_metadata(subtype: &str) -> (String, String) {
    (
        eminence_handler(subtype),
        format!("command-or-battlefield-other-{subtype}-cost-v1"),
    )
}
#[pyfunction]
fn native_port_c10_eminence_descriptor(py: Python<'_>, subtype: &str) -> PyResult<Py<PyDict>> {
    let handler = eminence_handler(subtype);
    let d = PyDict::new(py);
    d.set_item("handler_id", handler)?;
    d.set_item("schema_version", 1)?;
    d.set_item("event", EMINENCE_EVENT)?;
    d.set_item("subtype", subtype)?;
    d.set_item("amount", 1)?;
    Ok(d.unbind())
}
#[pyfunction]
fn native_port_c10_eminence_parent(program: &Value<'_>) -> PyResult<i8> {
    let handlers = program.getattr("handlers")?;
    let mut markers = Vec::new();
    for entry in handlers.try_iter()? {
        let entry = entry?;
        let handler = get(&entry, "handler_id")?;
        if handler.eq(eminence_handler("sphinx"))? {
            markers.push(1)
        } else if handler.eq(eminence_handler("dragon"))? {
            markers.push(2)
        }
    }
    let provenance = program
        .getattr("provenance")
        .unwrap_or_else(|_| PyDict::new(program.py()).into_any());
    let template = get(&provenance, "template_id")?;
    let known = template.eq("command-or-battlefield-other-sphinx-cost-v1")?
        || template.eq("command-or-battlefield-other-dragon-cost-v1")?;
    if markers.is_empty()
        && !known
        && !contains(&program.getattr("capability_dependencies")?, EMINENCE_CAP)?
    {
        return Ok(0);
    }
    if markers.len() != 1
        || handlers.len()? != 1
        || !program.getattr("event")?.eq(EMINENCE_EVENT)?
        || !program.getattr("active_zone")?.eq("all")?
        || program.getattr("effects")?.is_truthy()?
        || !program.getattr("event_condition")?.is_none()
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
    {
        return Ok(-1);
    }
    Ok(markers[0])
}
#[pyfunction]
fn native_port_c10_eminence_header(
    seat: &str,
    active: Vec<String>,
    face_down: bool,
    row: &Value<'_>,
) -> PyResult<bool> {
    if face_down || !active.iter().any(|value| value == seat) {
        return Ok(false);
    }
    let subtypes: Vec<String> = row.getattr("subtypes")?.extract()?;
    Ok(subtypes
        .iter()
        .any(|value| value.eq_ignore_ascii_case("sphinx") || value.eq_ignore_ascii_case("dragon")))
}
#[pyfunction]
fn native_port_c10_eminence_source(source: &Value<'_>, zone: &str, seat: &str) -> PyResult<bool> {
    Ok(source.getattr("zone")?.eq(zone)?
        && source.getattr("controller")?.eq(seat)?
        && !source.getattr("phased_out")?.is_truthy()?)
}

#[pyfunction]
fn native_port_c10_life_selection(
    item: &Value<'_>,
    raw: &Value<'_>,
    active: &Value<'_>,
) -> PyResult<Option<(String, String)>> {
    let kind = item.getattr("kind")?;
    let context = item.getattr("context")?;
    let modes = item.getattr("modes")?;
    if (!kind.eq("triggered_ability")? && !kind.eq("triggered_ability_copy")?)
        || !get(&context, "currently_resolving")?.is(&PyBool::new(item.py(), true))
        || !get(&context, "event")?.eq("step.begin")?
        || modes.len()? != 1
    {
        return Ok(None);
    }
    let selected = modes.get_item(0)?;
    let mode = if selected.eq("mode_1")? {
        "lost"
    } else if selected.eq("mode_2")? {
        "gained"
    } else {
        return Ok(None);
    };
    let expected = native_port_c10_life_effect(item.py(), mode)?
        .into_bound(item.py())
        .into_any();
    if !map(raw)? || !same_map(raw, &expected)? {
        return Ok(None);
    }
    let controller = item.getattr("controller")?;
    let player = if mode == "lost" {
        let targets = item.getattr("targets")?;
        if !get(&context, "targets_revalidated")?.is(&PyBool::new(item.py(), true))
            || targets.len()? != 1
        {
            return Ok(None);
        }
        let target = targets.get_item(0)?;
        if target.is_none() || target.eq(&controller)? || !active.contains(&target)? {
            return Ok(None);
        }
        target.extract::<String>()?
    } else {
        controller.extract::<String>()?
    };
    Ok(Some((mode.to_owned(), player)))
}
#[pyfunction]
fn native_port_c10_life_history_current(history: &Value<'_>, turn: &Value<'_>) -> PyResult<bool> {
    if history.is_none() {
        return Ok(false);
    }
    Ok(
        np_python_bridge::python_scalar_bridge::exact_int(&history.getattr("schema_version")?, 1)?
            && history.getattr("turn_sequence")?.eq(turn)?,
    )
}
#[pyfunction]
fn native_port_c10_life_resolved(
    py: Python<'_>,
    mode: &str,
    player: &str,
    amount: i64,
) -> PyResult<Option<Py<PyDict>>> {
    if amount == 0 {
        return Ok(None);
    }
    let d = PyDict::new(py);
    d.set_item("op", "life")?;
    d.set_item("player", player)?;
    d.set_item("delta", if mode == "lost" { -amount } else { amount })?;
    Ok(Some(d.unbind()))
}
#[pyfunction]
fn native_port_c10_dragon_binding(item: &Value<'_>, raw: &Value<'_>) -> PyResult<bool> {
    let kind = item.getattr("kind")?;
    let context = item.getattr("context")?;
    let expected = native_port_c10_dragon_effects(item.py())?
        .into_bound(item.py())
        .get_item(0)?;
    Ok(
        (kind.eq("triggered_ability")? || kind.eq("triggered_ability_copy")?)
            && get(&context, "currently_resolving")?.is(&PyBool::new(item.py(), true))
            && get(&context, "event")?.eq("creature.attacks")?
            && map(raw)?
            && same_map(raw, &expected)?,
    )
}
#[pyfunction]
fn native_port_c10_dragon_draw(py: Python<'_>, player: &str, count: usize) -> PyResult<Py<PyDict>> {
    let d = PyDict::new(py);
    d.set_item("op", "draw")?;
    d.set_item("player", player)?;
    d.set_item("count", count)?;
    d.set_item("private", true)?;
    Ok(d.unbind())
}
#[pyfunction]
fn native_port_c10_plot_live_item(item: &Value<'_>, actor: &str) -> PyResult<bool> {
    if item.is_none() {
        return Ok(false);
    }
    let kind = item.getattr("kind")?;
    let context = item.getattr("context")?;
    Ok(
        (kind.eq("triggered_ability")? || kind.eq("triggered_ability_copy")?)
            && item.getattr("controller")?.eq(actor)?
            && get(&context, "currently_resolving")?.is(&PyBool::new(item.py(), true))
            && !item.getattr("targets")?.is_truthy()?,
    )
}
#[pyfunction]
fn native_port_c10_plot_live_card(card: &Value<'_>, actor: &str, identity: &str) -> PyResult<bool> {
    Ok(!card.is_none()
        && card.getattr("zone")?.eq("hand")?
        && card.getattr("owner")?.eq(actor)?
        && card.getattr("logical_object_id")?.eq(identity)?)
}
#[pyfunction]
fn native_port_c10_plot_did_exile(card: &Value<'_>, previous: &str) -> PyResult<bool> {
    Ok(!card.is_none()
        && card.getattr("zone")?.eq("exile")?
        && !card.getattr("logical_object_id")?.eq(previous)?
        && card.getattr("is_card_object")?.is_truthy()?)
}

#[pyfunction]
fn native_port_c10_life_template(py: Python<'_>, index: i64) -> PyResult<Option<Py<PyTuple>>> {
    if index == 0 {
        return Ok(None);
    }
    let mode = if index == 1 { "lost" } else { "gained" };
    let effect = native_port_c10_life_effect(py, mode)?.into_bound(py);
    let effects = PyTuple::new(py, [effect])?.into_any();
    let schema = if mode == "lost" {
        native_port_c10_life_target(py)?.into_bound(py).into_any()
    } else {
        py.None().into_bound(py)
    };
    let mechanics = PyTuple::new(py, [LIFE_MECHANIC, "cr-119-life"])?.into_any();
    let title = PyString::new(py, &format!("repeat-player-turn-life-{mode}-v1")).into_any();
    Ok(Some(
        PyTuple::new(py, [title, effects, schema, mechanics])?.unbind(),
    ))
}
#[pyfunction]
fn native_port_c10_plot_template(py: Python<'_>) -> PyResult<Py<PyTuple>> {
    let effect = native_port_c10_plot_effect(py)?.into_bound(py);
    let title = PyString::new(py, "optional-hand-nonland-plot-three-v1").into_any();
    let effects = PyTuple::new(py, [effect])?.into_any();
    let schema = py.None().into_bound(py);
    let mechanics = PyTuple::new(py, [PLOT_MECHANIC])?.into_any();
    Ok(PyTuple::new(py, [title, effects, schema, mechanics])?.unbind())
}
#[pyfunction]
fn native_port_c10_pirate_template(py: Python<'_>) -> PyResult<Py<PyTuple>> {
    let effect = native_port_c10_pirate_effect(py)?.into_bound(py);
    let title = PyString::new(py, "target-controller-three-pirate-damage-control-v1").into_any();
    let effects = PyTuple::new(py, [effect])?.into_any();
    let schema = native_port_c10_pirate_schema(py)?.into_bound(py).into_any();
    let mechanics = PyTuple::new(py, [PIRATE_MECHANIC, "cr-115-targets"])?.into_any();
    Ok(PyTuple::new(py, [title, effects, schema, mechanics])?.unbind())
}
#[pyfunction]
fn native_port_c10_dragon_template(py: Python<'_>) -> PyResult<Py<PyTuple>> {
    let title = PyString::new(py, "dragon-declared-attack-draw-private-permanent-v1").into_any();
    let effects = native_port_c10_dragon_effects(py)?
        .into_bound(py)
        .into_any();
    let schema = py.None().into_bound(py);
    let mechanics = PyTuple::new(
        py,
        [
            DRAGON_MECHANIC,
            "cr-121-drawing-a-card",
            "fixed-private-hand-entry",
            "fixed-public-zone-move",
        ],
    )?
    .into_any();
    Ok(PyTuple::new(py, [title, effects, schema, mechanics])?.unbind())
}

#[pyfunction]
fn native_port_c10_eminence_component(
    py: Python<'_>,
    subject: &Value<'_>,
    card_name: &str,
    subtype: &str,
    source_reference: &Value<'_>,
    descriptor: &Value<'_>,
) -> PyResult<Option<Py<PyTuple>>> {
    if subject.is_none() {
        return Ok(None);
    }
    let source = source_reference.call1((card_name,))?;
    if !source.call_method1("matches", (subject,))?.is_truthy()? {
        return Ok(None);
    }
    let (_, template) = native_port_c10_eminence_metadata(subtype);
    let title = PyString::new(py, &template).into_any();
    let descriptor = descriptor.call0()?;
    let capabilities = PyTuple::new(py, [EMINENCE_CAP])?.into_any();
    Ok(Some(
        PyTuple::new(py, [title, descriptor, capabilities])?.unbind(),
    ))
}

#[pyfunction]
fn native_port_c10_pirate_qualifies(count: usize) -> bool {
    count >= 3
}
