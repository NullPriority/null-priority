use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySet, PyString, PyTuple};

#[pyfunction]
fn c10_shrine_reveal_effect<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
    let effect = PyDict::new(py);
    effect.set_item("op", "reveal_until_optional_shrine_entry")?;
    effect.set_item("schema_version", 1)?;
    effect.set_item("player", "$controller")?;
    Ok(effect)
}

#[pyfunction]
fn c10_shrine_reveal_template<'py>(
    py: Python<'py>,
    text: &Bound<'py, PyAny>,
    matcher: &Bound<'py, PyAny>,
    effect: &Bound<'py, PyAny>,
    mechanic: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let words = text.call_method0("split")?;
    let normalized = PyString::new(py, " ").call_method1("join", (words,))?;
    if !matcher.call1((normalized,))?.is_truthy()? {
        return Ok(py.None().into_bound(py));
    }
    let effects = PyTuple::new(py, [effect.call0()?])?;
    let mechanics = PyTuple::new(py, [mechanic])?;
    Ok(PyTuple::new(
        py,
        [
            PyString::new(py, "reveal-first-shrine-optional-entry-shuffle-v1").into_any(),
            effects.into_any(),
            py.None().into_bound(py),
            mechanics.into_any(),
        ],
    )?
    .into_any())
}

#[pyfunction]
fn c10_single_effect_node_dependencies<'py>(
    py: Python<'py>,
    effects: &Bound<'py, PyAny>,
    target: &Bound<'py, PyAny>,
    mechanics: &Bound<'py, PyAny>,
    mechanic: &Bound<'py, PyAny>,
    expected: &Bound<'py, PyAny>,
    frozen: &Bound<'py, PyAny>,
    dependencies: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    if !target.is_none() || !mechanics.contains(mechanic)? || effects.len()? != 1 {
        return Ok(PyTuple::empty(py).into_any());
    }
    let actual = frozen.call1((effects.get_item(0)?,))?;
    let expected = frozen.call1((expected.call0()?,))?;
    if !actual.eq(expected)? {
        return Ok(PyTuple::empty(py).into_any());
    }
    Ok((*dependencies).clone())
}

#[pyfunction]
fn c10_shrine_reveal_program_required<'py>(
    program: &Bound<'py, PyAny>,
    capability: &Bound<'py, PyAny>,
    operation: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    if program
        .getattr("capability_dependencies")?
        .contains(capability)?
    {
        return Ok(true);
    }
    for effect in program.getattr("effects")?.try_iter()? {
        if effect?.call_method1("get", ("op",))?.eq(operation)? {
            return Ok(true);
        }
    }
    Ok(false)
}

#[pyfunction]
fn c10_shrine_reveal_carrier_valid<'py>(
    program: &Bound<'py, PyAny>,
    required: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    if !required.is_truthy()? {
        return Ok(false);
    }
    let py = program.py();
    let scope = PyTuple::new(
        py,
        [program.getattr("event")?, program.getattr("active_zone")?],
    )?;
    Ok(
        scope.eq(PyTuple::new(py, ["permanent.enter.self", "battlefield"])?)?
            && program
                .getattr("ability_id")?
                .call_method1("startswith", ("trigger:",))?
                .is_truthy()?
            && program.getattr("event_condition")?.is_none()
            && !program.getattr("handlers")?.is_truthy()?
            && program.getattr("cost_schema")?.is_none()
            && program.getattr("trigger_limit")?.is_none(),
    )
}

#[pyfunction]
fn c10_shrine_choice_header<'py>(
    effect: &Bound<'py, PyAny>,
    context: &Bound<'py, PyAny>,
    operation: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    let actor = context.getattr("actor")?;
    if effect.call_method1("get", ("op",))?.ne(operation)? {
        return Ok(false);
    }
    let version = effect.call_method1("get", ("schema_version",))?;
    if !version.is_exact_instance_of::<PyInt>()
        || effect.get_item("schema_version")?.ne(1)?
        || effect.call_method1("get", ("player",))?.ne(&actor)?
        || actor.ne(context.getattr("stack_controller")?)?
    {
        return Ok(false);
    }
    Ok(true)
}

#[pyfunction]
fn c10_shrine_selected_valid<'py>(
    selected: &Bound<'py, PyAny>,
    mapping: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    if !selected.is_instance(mapping)? {
        return Ok(false);
    }
    let py = selected.py();
    let actual = py.import("builtins")?.getattr("set")?.call1((selected,))?;
    let expected = PySet::new(py, ["ref", "identity"])?;
    Ok(actual.eq(expected)?)
}

#[pyfunction]
fn c10_shrine_current_row_valid<'py>(
    py: Python<'py>,
    row: &Bound<'py, PyAny>,
    actor: &Bound<'py, PyAny>,
    identity: &Bound<'py, PyAny>,
    matcher: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    if row.is_none()
        || row.getattr("owner")?.ne(actor)?
        || row.getattr("logical_object_id")?.ne(identity)?
    {
        return Ok(false);
    }
    let subtypes = py
        .import("builtins")?
        .getattr("list")?
        .call1((row.getattr("subtypes")?,))?;
    matcher
        .call1((subtypes, row.getattr("physical_card")?))?
        .is_truthy()
}

#[pyfunction]
fn c10_shrine_selected_reference_valid<'py>(
    refs: &Bound<'py, PyAny>,
    selected: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    Ok(!refs.get_item(0)?.ne(selected.get_item("ref")?)?)
}

#[pyfunction]
fn c10_shrine_response_valid<'py>(
    py: Python<'py>,
    effect: &Bound<'py, PyAny>,
    response: &Bound<'py, PyAny>,
    continuation: &Bound<'py, PyAny>,
    refs: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    let builtins = py.import("builtins")?;
    let fields = builtins.getattr("set")?.call1((effect,))?;
    let expected = PySet::new(
        py,
        ["op", "schema_version", "player", "_stack_ref", "_selected"],
    )?;
    if fields.ne(expected)?
        || effect
            .get_item("_stack_ref")?
            .ne(continuation.getattr("stack_ref")?)?
    {
        return Ok(false);
    }
    let response_fields = builtins.getattr("set")?.call1((response,))?;
    let permitted = PySet::new(py, ["action", "action_id", "choice_schema", "cards"])?;
    if response_fields
        .call_method1("difference", (permitted,))?
        .is_truthy()?
    {
        return Ok(false);
    }
    if !(refs.is_instance_of::<PyTuple>() || refs.is_instance_of::<PyList>()) || refs.len()? > 1 {
        return Ok(false);
    }
    for reference in refs.try_iter()? {
        if !reference?.is_exact_instance_of::<PyString>() {
            return Ok(false);
        }
    }
    Ok(true)
}

#[pyfunction]
fn c10_shrine_entry_envelope_valid<'py>(
    py: Python<'py>,
    effect: &Bound<'py, PyAny>,
    context: &Bound<'py, PyAny>,
    entry_inputs: &Bound<'py, PyAny>,
    pending_choice: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    let fields = py.import("builtins")?.getattr("set")?.call1((effect,))?;
    let allowed = PySet::new(
        py,
        [
            "op",
            "schema_version",
            "player",
            "_stack_ref",
            "_selected",
            "phase",
        ],
    )?;
    allowed.add(entry_inputs)?;
    allowed.add(pending_choice)?;
    if fields.call_method1("difference", (allowed,))?.is_truthy()? {
        return Ok(false);
    }
    Ok(!effect
        .call_method1("get", ("_stack_ref",))?
        .ne(context.getattr("stack_ref")?)?)
}

#[pyfunction]
fn c10_shrine_initial_fields_valid<'py>(
    py: Python<'py>,
    effect: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    let actual = py.import("builtins")?.getattr("set")?.call1((effect,))?;
    Ok(actual.eq(PySet::new(py, ["op", "schema_version", "player"])?)?)
}

#[pyfunction]
fn c10_shrine_is_entry_phase(effect: &Bound<'_, PyAny>) -> PyResult<bool> {
    effect.call_method1("get", ("phase",))?.eq("enter")
}

#[pyfunction]
fn c10_shrine_should_offer(matched: &Bound<'_, PyAny>) -> PyResult<bool> {
    matched.is_truthy()
}

#[pyfunction]
fn c10_shrine_is_decline(refs: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(!refs.is_truthy()?)
}

#[pyfunction]
fn c10_shrine_shuffle_effect<'py>(
    py: Python<'py>,
    actor: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(py);
    result.set_item("op", "shuffle_controller_library")?;
    result.set_item("player", actor)?;
    Ok(result)
}

#[pyfunction]
fn c10_shrine_refs<'py>(
    py: Python<'py>,
    rows: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyTuple>> {
    let refs = PyList::empty(py);
    for row in rows.try_iter()? {
        refs.append(row?.getattr("ref")?)?;
    }
    PyTuple::new(py, refs.iter())
}

#[pyfunction]
fn c10_shrine_reveal_intents<'py>(
    py: Python<'py>,
    actor: &Bound<'py, PyAny>,
    rows: &Bound<'py, PyAny>,
    context: &Bound<'py, PyAny>,
    intent_type: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyTuple>> {
    if !rows.is_truthy()? {
        return Ok(PyTuple::empty(py));
    }
    let kwargs = PyDict::new(py);
    kwargs.set_item("public", true)?;
    kwargs.set_item("announce_public_prefix", true)?;
    let intent = intent_type.call(
        (
            actor,
            actor,
            actor,
            c10_shrine_refs(py, rows)?,
            context.getattr("stack_label")?,
        ),
        Some(&kwargs),
    )?;
    PyTuple::new(py, [intent])
}

#[pyfunction]
fn c10_shrine_entry_intent<'py>(
    py: Python<'py>,
    actor: &Bound<'py, PyAny>,
    row: &Bound<'py, PyAny>,
    context: &Bound<'py, PyAny>,
    retained: &Bound<'py, PyAny>,
    controller: &Bound<'py, PyAny>,
    frozen: &Bound<'py, PyAny>,
    intent_type: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let kwargs = PyDict::new(py);
    kwargs.set_item("actor", actor)?;
    kwargs.set_item("object_refs", PyTuple::new(py, [row.getattr("ref")?])?)?;
    kwargs.set_item("expected_zones", PyTuple::new(py, ["library"])?)?;
    kwargs.set_item("destination", "battlefield")?;
    kwargs.set_item("reason", context.getattr("stack_label")?)?;
    kwargs.set_item("owned_only", true)?;
    kwargs.set_item("battlefield_controller", controller)?;
    kwargs.set_item(
        "aura_targets",
        frozen.call1((retained.get_item("aura_targets")?,))?,
    )?;
    kwargs.set_item(
        "battle_protectors",
        frozen.call1((retained.get_item("battle_protectors")?,))?,
    )?;
    let selections = py
        .import("builtins")?
        .getattr("tuple")?
        .call1((retained.get_item("replacement_selections")?,))?;
    kwargs.set_item("replacement_selections", selections)?;
    intent_type.call((), Some(&kwargs))
}

#[pyfunction]
fn c10_shrine_choice_projection<'py>(
    py: Python<'py>,
    context: &Bound<'py, PyAny>,
    row: &Bound<'py, PyAny>,
    operation: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(py);
    result.set_item("stack", context.getattr("stack_ref")?)?;
    result.set_item("operation", operation)?;
    let object = PyDict::new(py);
    object.set_item("id", row.getattr("ref")?)?;
    object.set_item("name", row.getattr("printed_name")?)?;
    result.set_item("objects", PyList::new(py, [object])?)?;
    Ok(result)
}

#[pyfunction]
fn c10_shrine_selected_continuation<'py>(
    py: Python<'py>,
    effect: &Bound<'py, PyAny>,
    context: &Bound<'py, PyAny>,
    row: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let result = py.import("builtins")?.getattr("dict")?.call1((effect,))?;
    result.set_item("_stack_ref", context.getattr("stack_ref")?)?;
    let selected = PyDict::new(py);
    selected.set_item("ref", row.getattr("ref")?)?;
    selected.set_item("identity", row.getattr("logical_object_id")?)?;
    result.set_item("_selected", selected)?;
    Ok(result)
}

#[pyfunction]
fn c10_shrine_entry_continuation<'py>(
    py: Python<'py>,
    effect: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let result = py.import("builtins")?.getattr("dict")?.call1((effect,))?;
    result.set_item("phase", "enter")?;
    Ok(result)
}

#[pyfunction]
fn c10_saga_return_effect<'py>(
    py: Python<'py>,
    mode: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let operation = if mode.eq(1)? {
        "bounce"
    } else if mode.eq(2)? {
        "return_graveyard_card_to_owner_hand"
    } else {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "A Saga return has exactly two modes",
        ));
    };
    let effect = PyDict::new(py);
    effect.set_item("op", operation)?;
    effect.set_item("card", "$target.0")?;
    Ok(effect)
}

#[pyfunction]
fn c10_saga_return_schema<'py>(
    py: Python<'py>,
    mode: &Bound<'py, PyAny>,
    form_type: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(py);
    if mode.eq(1)? {
        result.set_item("zones", PyList::new(py, ["battlefield"])?)?;
        result.set_item("categories", PyList::new(py, ["permanent"])?)?;
        result.set_item("controller_relation", "you")?;
        result.set_item("count", 1)?;
        let first = PyDict::new(py);
        first.set_item("subtypes_any", PyTuple::new(py, ["saga"])?)?;
        let second = PyDict::new(py);
        second.set_item("types_all", PyTuple::new(py, ["creature", "enchantment"])?)?;
        let first = form_type.call((), Some(&first))?.call_method0("to_dict")?;
        let second = form_type.call((), Some(&second))?.call_method0("to_dict")?;
        result.set_item(
            "characteristic_forms_any",
            PyList::new(py, [first, second])?,
        )?;
        return Ok(result);
    }
    if mode.eq(2)? {
        result.set_item("zones", PyList::new(py, ["graveyard"])?)?;
        result.set_item("categories", PyList::new(py, ["card"])?)?;
        result.set_item("owner", "you")?;
        result.set_item("subtypes_any", PyList::new(py, ["saga"])?)?;
        result.set_item("count", 1)?;
        return Ok(result);
    }
    Err(pyo3::exceptions::PyValueError::new_err(
        "A Saga return has exactly two modes",
    ))
}

#[pyfunction]
fn c10_saga_return_template<'py>(
    py: Python<'py>,
    text: &Bound<'py, PyAny>,
    matcher: &Bound<'py, PyAny>,
    effect: &Bound<'py, PyAny>,
    schema: &Bound<'py, PyAny>,
    mechanic: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let words = text.call_method0("split")?;
    let normalized = PyString::new(py, " ").call_method1("join", (words,))?;
    let mode = matcher.call1((normalized,))?;
    if !mode.is_truthy()? {
        return Ok(py.None().into_bound(py));
    }
    let template =
        PyString::new(py, "optional-death-saga-return-{}-v1").call_method1("format", (&mode,))?;
    let effects = PyTuple::new(py, [effect.call1((&mode,))?])?;
    let target = schema.call1((&mode,))?;
    let mechanics = PyTuple::new(
        py,
        [
            (*mechanic).clone(),
            PyString::new(py, "cr-115-targets").into_any(),
        ],
    )?;
    Ok(PyTuple::new(
        py,
        [template, effects.into_any(), target, mechanics.into_any()],
    )?
    .into_any())
}

#[pyfunction]
fn c10_saga_return_node_dependencies<'py>(
    py: Python<'py>,
    effects: &Bound<'py, PyAny>,
    target: &Bound<'py, PyAny>,
    mechanics: &Bound<'py, PyAny>,
    mechanic: &Bound<'py, PyAny>,
    frozen: &Bound<'py, PyAny>,
    effect: &Bound<'py, PyAny>,
    schema: &Bound<'py, PyAny>,
    dependencies: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    if effects.len()? != 1 || !mechanics.contains(mechanic)? {
        return Ok(PyTuple::empty(py).into_any());
    }
    for (mode, owner) in [
        (1, "permanent.return.owner_hand"),
        (2, "card.return.own_graveyard_to_owner_hand"),
    ] {
        let actual = frozen.call1((effects.get_item(0)?,))?;
        let expected = frozen.call1((effect.call1((mode,))?,))?;
        if !actual.eq(expected)? {
            continue;
        }
        let actual_target = if target.is_truthy()? {
            (*target).clone()
        } else {
            PyDict::new(py).into_any()
        };
        let actual_target = frozen.call1((actual_target,))?;
        let expected_target = frozen.call1((schema.call1((mode,))?,))?;
        if actual_target.eq(expected_target)? {
            let result = PyList::empty(py);
            for dependency in dependencies.try_iter()? {
                result.append(dependency?)?;
            }
            result.append(owner)?;
            return Ok(PyTuple::new(py, result.iter())?.into_any());
        }
    }
    Ok(PyTuple::empty(py).into_any())
}

#[pyfunction]
fn c10_saga_return_schema_matches<'py>(
    py: Python<'py>,
    value: &Bound<'py, PyAny>,
    mapping: &Bound<'py, PyAny>,
    field: &Bound<'py, PyAny>,
    frozen: &Bound<'py, PyAny>,
    schema: &Bound<'py, PyAny>,
    effect: &Bound<'py, PyAny>,
    mechanic: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    if !value.is_instance(mapping)? {
        return Ok(false);
    }
    let version = value.call_method1("get", (field,))?;
    if !version.is_exact_instance_of::<PyInt>() || value.get_item(field)?.ne(1)? {
        return Ok(false);
    }
    let actual = py.import("builtins")?.getattr("set")?.call1((value,))?;
    let expected = PySet::new(py, ["mode_count", "min_modes", "max_modes", "modes"])?;
    expected.add(field)?;
    if actual.ne(expected)? {
        return Ok(false);
    }
    for key in ["mode_count", "min_modes", "max_modes"] {
        if !value
            .call_method1("get", (key,))?
            .is_exact_instance_of::<PyInt>()
        {
            return Ok(false);
        }
    }
    let modes = value.call_method1("get", ("modes",))?;
    let count = value.get_item("mode_count")?;
    let minimum = value.get_item("min_modes")?;
    let maximum = value.get_item("max_modes")?;
    if count.ne(0)? || minimum.ne(0)? || maximum.ne(1)? || !modes.is_instance(mapping)? {
        return Ok(false);
    }
    let tuple = py.import("builtins")?.getattr("tuple")?;
    if tuple
        .call1((&modes,))?
        .ne(PyTuple::new(py, ["mode_1", "mode_2"])?)?
    {
        return Ok(false);
    }
    for index in [1, 2] {
        let key = format!("mode_{index}");
        let branch = modes.get_item(&key)?;
        if !branch.is_instance(mapping)? {
            return Ok(false);
        }
        let actual = py.import("builtins")?.getattr("set")?.call1((&branch,))?;
        if actual.ne(PySet::new(py, ["groups", "effects", "mechanics"])?)? {
            return Ok(false);
        }
        let groups = branch.get_item("groups")?;
        let expected_group = py
            .import("builtins")?
            .getattr("dict")?
            .call1((schema.call1((index,))?,))?;
        expected_group.set_item("id", format!("mode_{index}_target_1"))?;
        if !(groups.is_instance_of::<PyTuple>() || groups.is_instance_of::<PyList>())
            || groups.len()? != 1
        {
            return Ok(false);
        }
        let group = groups.get_item(0)?;
        if !group.is_instance(mapping)?
            || frozen
                .call1((group,))?
                .ne(frozen.call1((expected_group,))?)?
        {
            return Ok(false);
        }
        let effects = branch.get_item("effects")?;
        if !(effects.is_instance_of::<PyTuple>() || effects.is_instance_of::<PyList>())
            || effects.len()? != 1
        {
            return Ok(false);
        }
        let actual_effect = effects.get_item(0)?;
        if !actual_effect.is_instance(mapping)?
            || frozen
                .call1((actual_effect,))?
                .ne(frozen.call1((effect.call1((index,))?,))?)?
        {
            return Ok(false);
        }
        let mechanics = branch.get_item("mechanics")?;
        if !(mechanics.is_instance_of::<PyTuple>() || mechanics.is_instance_of::<PyList>())
            || !mechanics.contains(mechanic)?
        {
            return Ok(false);
        }
    }
    Ok(true)
}

#[pyfunction]
fn c10_saga_return_runtime<'py>(
    py: Python<'py>,
    program: &Bound<'py, PyAny>,
    capability: &Bound<'py, PyAny>,
    field: &Bound<'py, PyAny>,
    mapping: &Bound<'py, PyAny>,
    matches_schema: &Bound<'py, PyAny>,
    dependencies: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let target = program.getattr("target_schema")?;
    let marked = program
        .getattr("capability_dependencies")?
        .contains(capability)?
        || (target.is_instance(mapping)? && target.contains(field)?);
    if !marked {
        return Ok(PyTuple::empty(py).into_any());
    }
    let scope = PyTuple::new(
        py,
        [program.getattr("event")?, program.getattr("active_zone")?],
    )?;
    if scope.ne(PyTuple::new(py, ["creature.dies.self", "battlefield"])?)?
        || !program
            .getattr("ability_id")?
            .call_method1("startswith", ("trigger:",))?
            .is_truthy()?
        || !program.getattr("event_condition")?.is_none()
        || program.getattr("effects")?.is_truthy()?
        || program.getattr("handlers")?.is_truthy()?
        || !program.getattr("cost_schema")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || !matches_schema.call1((target,))?.is_truthy()?
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Optional Saga return requires its original source death and two exact modes",
        ));
    }
    let result = PyList::empty(py);
    for value in dependencies.try_iter()? {
        result.append(value?)?;
    }
    result.append("permanent.return.owner_hand")?;
    result.append("card.return.own_graveyard_to_owner_hand")?;
    Ok(PyTuple::new(py, result.iter())?.into_any())
}

#[pyfunction]
fn c10_saga_return_bind_scope<'py>(
    py: Python<'py>,
    modal: &Bound<'py, PyAny>,
    card_name: &Bound<'py, PyAny>,
    matcher: &Bound<'py, PyAny>,
    source_type: &Bound<'py, PyAny>,
    field: &Bound<'py, PyAny>,
    matches_schema: &Bound<'py, PyAny>,
    replace: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let subject = matcher.call1((modal.getattr("context_prefix")?,))?;
    if subject.is_none()
        || !source_type
            .call1((card_name,))?
            .call_method1("matches", (subject,))?
            .is_truthy()?
    {
        return Ok((*modal).clone());
    }
    let candidate = py
        .import("builtins")?
        .getattr("dict")?
        .call1((modal.getattr("target_schema")?,))?;
    candidate.set_item(field, 1)?;
    if !matches_schema.call1((&candidate,))?.is_truthy()? {
        return Ok((*modal).clone());
    }
    let kwargs = PyDict::new(py);
    kwargs.set_item("_target_schema", candidate)?;
    replace.call((modal,), Some(&kwargs))
}

#[pyfunction]
fn c10_treasure_saga_dragon<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
    let characteristics = PyDict::new(py);
    characteristics.set_item("type_line", "Token Creature — Dragon")?;
    characteristics.set_item("literal_token_name_version", 1)?;
    characteristics.set_item("colors", PyList::new(py, ["R"])?)?;
    characteristics.set_item("power", "6")?;
    characteristics.set_item("toughness", "6")?;
    characteristics.set_item("keywords", PyList::new(py, ["Flying"])?)?;
    let effect = PyDict::new(py);
    effect.set_item("op", "create_token")?;
    effect.set_item("controller", "$controller")?;
    effect.set_item("name", "Dragon Token")?;
    effect.set_item("quantity", 1)?;
    effect.set_item("characteristics", characteristics)?;
    Ok(effect)
}

#[pyfunction]
fn c10_treasure_saga_effects<'py>(
    py: Python<'py>,
    treasure: &Bound<'py, PyAny>,
    operation: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyTuple>> {
    let first = treasure.call1((1,))?;
    let second = PyDict::new(py);
    second.set_item("op", operation)?;
    second.set_item("schema_version", 1)?;
    second.set_item("player", "$controller")?;
    PyTuple::new(py, [first, second.into_any()])
}

#[pyfunction]
fn c10_treasure_saga_template<'py>(
    py: Python<'py>,
    text: &Bound<'py, PyAny>,
    matcher: &Bound<'py, PyAny>,
    effects: &Bound<'py, PyAny>,
    mechanic: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let words = text.call_method0("split")?;
    let normalized = PyString::new(py, " ").call_method1("join", (words,))?;
    if !matcher.call1((normalized,))?.is_truthy()? {
        return Ok(py.None().into_bound(py));
    }
    let result_effects = effects.call0()?;
    let mechanics = PyTuple::new(
        py,
        [
            (*mechanic).clone(),
            PyString::new(py, "cr-111-tokens").into_any(),
            PyString::new(py, "flying").into_any(),
        ],
    )?;
    Ok(PyTuple::new(
        py,
        [
            PyString::new(py, "saga-treasure-threshold-sacrifice-dragon-v1").into_any(),
            result_effects,
            py.None().into_bound(py),
            mechanics.into_any(),
        ],
    )?
    .into_any())
}

#[pyfunction]
fn c10_treasure_saga_node_dependencies<'py>(
    py: Python<'py>,
    effects: &Bound<'py, PyAny>,
    target: &Bound<'py, PyAny>,
    mechanics: &Bound<'py, PyAny>,
    mechanic: &Bound<'py, PyAny>,
    expected: &Bound<'py, PyAny>,
    frozen: &Bound<'py, PyAny>,
    dependencies: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    if !target.is_none() || !mechanics.contains(mechanic)? || effects.len()? != 2 {
        return Ok(PyTuple::empty(py).into_any());
    }
    let left = PyList::empty(py);
    for effect in effects.try_iter()? {
        left.append(frozen.call1((effect?,))?)?;
    }
    let right = PyList::empty(py);
    for effect in expected.call0()?.try_iter()? {
        right.append(frozen.call1((effect?,))?)?;
    }
    if !PyTuple::new(py, left.iter())?.eq(PyTuple::new(py, right.iter())?)? {
        return Ok(PyTuple::empty(py).into_any());
    }
    Ok((*dependencies).clone())
}

#[pyfunction]
fn c10_treasure_saga_carrier_valid<'py>(
    py: Python<'py>,
    program: &Bound<'py, PyAny>,
    required: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    if !required.is_truthy()? {
        return Ok(false);
    }
    let events = PySet::new(
        py,
        [
            "saga.chapter.1",
            "saga.chapter.2",
            "saga.chapter.3",
            "saga.chapter.4",
        ],
    )?;
    Ok(events.contains(program.getattr("event")?)?
        && !program.getattr("active_zone")?.ne("battlefield")?
        && program
            .getattr("coverage")?
            .contains("saga_chapter_dispatch")?
        && !program.getattr("handlers")?.is_truthy()?
        && program.getattr("cost_schema")?.is_none()
        && program.getattr("event_condition")?.is_none()
        && program.getattr("trigger_limit")?.is_none())
}

#[pyfunction]
fn c10_treasure_saga_choice_valid<'py>(
    py: Python<'py>,
    effect: &Bound<'py, PyAny>,
    context: &Bound<'py, PyAny>,
    operation: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    let fields = py.import("builtins")?.getattr("set")?.call1((effect,))?;
    let expected = PySet::new(
        py,
        [
            "op",
            "schema_version",
            "player",
            "source_object_id",
            "source_identity",
            "stack_ref",
        ],
    )?;
    if fields.ne(expected)? || effect.call_method1("get", ("op",))?.ne(operation)? {
        return Ok(false);
    }
    let version = effect.call_method1("get", ("schema_version",))?;
    if !version.is_exact_instance_of::<PyInt>() || effect.get_item("schema_version")?.ne(1)? {
        return Ok(false);
    }
    if effect.get_item("player")?.ne(context.getattr("actor")?)?
        || context
            .getattr("actor")?
            .ne(context.getattr("stack_controller")?)?
        || effect
            .get_item("stack_ref")?
            .ne(context.getattr("stack_ref")?)?
    {
        return Ok(false);
    }
    Ok(true)
}

#[pyfunction]
fn c10_treasure_saga_bind<'py>(
    py: Python<'py>,
    host: &Bound<'py, PyAny>,
    item: &Bound<'py, PyAny>,
    raw: &Bound<'py, PyAny>,
    operation: &Bound<'py, PyAny>,
    dependencies: &Bound<'py, PyAny>,
    effects: &Bound<'py, PyAny>,
    frozen: &Bound<'py, PyAny>,
    runtime: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    if raw.call_method1("get", ("op",))?.ne(operation)? {
        return Ok((*raw).clone());
    }
    let semantic_key = item.getattr("semantic_key")?;
    let program = if semantic_key.is_truthy()? {
        host.getattr("semantics")?
            .call_method1("get", (item.getattr("semantic_key")?,))?
    } else {
        py.None().into_bound(py)
    };
    let kinds = PySet::new(py, ["triggered_ability", "triggered_ability_copy"])?;
    if !kinds.contains(item.getattr("kind")?)? {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Treasure threshold lost its original resolving Saga chapter",
        ));
    }
    let resolving = item
        .getattr("context")?
        .call_method1("get", ("currently_resolving",))?;
    let true_value = py.import("builtins")?.getattr("True")?;
    if !resolving.is(&true_value)
        || program.is_none()
        || !host
            .call_method1("semantic_program_is_current_trusted", (&program,))?
            .is_truthy()?
        || !runtime.call1((&program,))?.is_truthy()?
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Treasure threshold lost its original resolving Saga chapter",
        ));
    }
    let set = py.import("builtins")?.getattr("set")?;
    let required = set.call1((dependencies,))?;
    let capabilities = set.call1((program.getattr("capability_dependencies")?,))?;
    if !required
        .call_method1("issubset", (capabilities,))?
        .is_truthy()?
        || frozen
            .call1((raw,))?
            .ne(frozen.call1((effects.call0()?.get_item(1)?,))?)?
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Treasure threshold lost its original resolving Saga chapter",
        ));
    }
    let identity = item
        .getattr("context")?
        .call_method1("get", ("source_logical_object_id",))?;
    let object_id = item.getattr("source_object_id")?;
    if !identity.is_exact_instance_of::<PyString>() || !object_id.is_exact_instance_of::<PyString>()
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "The original Saga incarnation is unavailable",
        ));
    }
    let result = py.import("builtins")?.getattr("dict")?.call1((raw,))?;
    result.set_item("player", item.getattr("controller")?)?;
    result.set_item("source_object_id", object_id)?;
    result.set_item("source_identity", identity)?;
    result.set_item("stack_ref", item.getattr("ref")?)?;
    Ok(result)
}

#[pyfunction]
fn c10_treasure_saga_enough<'py>(
    py: Python<'py>,
    host: &Bound<'py, PyAny>,
    actor: &Bound<'py, PyAny>,
    matcher: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let rows = PyList::empty(py);
    for card in host
        .getattr("state")?
        .getattr("cards")?
        .call_method0("values")?
        .try_iter()?
    {
        let card = card?;
        if card.getattr("zone")?.ne("battlefield")? {
            continue;
        }
        let data = host.call_method1("_effective_card_data", (&card,))?;
        let type_parts = host.getattr("_type_parts")?;
        let line = data.call_method1("get", ("type_line",))?;
        let line = if line.is_truthy()? {
            line
        } else {
            PyString::new(py, "").into_any()
        };
        let text = py.import("builtins")?.getattr("str")?.call1((line,))?;
        let (_, subtypes, _): (Bound<'py, PyAny>, Bound<'py, PyAny>, Bound<'py, PyAny>) =
            type_parts.call1((text,))?.extract()?;
        let controller = card.getattr("controller")?;
        let phased = card.getattr("phased_out")?;
        let sorted = py
            .import("builtins")?
            .getattr("sorted")?
            .call1((subtypes,))?;
        rows.append(PyTuple::new(
            py,
            [
                controller,
                PyBool::new(py, true).to_owned().into_any(),
                phased,
                sorted,
            ],
        )?)?;
    }
    matcher.call1((actor, rows))
}

#[pyfunction]
fn c10_saga_intent_init<'py>(
    py: Python<'py>,
    intent: &Bound<'py, PyAny>,
    freeze: &Bound<'py, PyAny>,
) -> PyResult<()> {
    for field in ["actor", "stack_ref", "source_object_id", "source_identity"] {
        let value = intent.getattr(field)?;
        if !value.is_exact_instance_of::<PyString>() || !value.is_truthy()? {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "Saga sacrifice requires its original source and resolving frame",
            ));
        }
    }
    let kwargs = PyDict::new(py);
    kwargs.set_item("field", "Saga sacrifice replacements")?;
    let values = freeze.call((intent.getattr("replacement_selections")?,), Some(&kwargs))?;
    if !values.is_instance_of::<PyTuple>() {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Saga sacrifice replacements require a sequence",
        ));
    }
    py.import("builtins")?
        .getattr("object")?
        .getattr("__setattr__")?
        .call1((intent, "replacement_selections", values))?;
    Ok(())
}

#[pyfunction]
fn c10_saga_intent_identity<'py>(
    py: Python<'py>,
    intent: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(py);
    for field in ["actor", "stack_ref", "source_object_id", "source_identity"] {
        result.set_item(field, intent.getattr(field)?)?;
    }
    Ok(result)
}

#[pyfunction]
fn c10_saga_intent_decode<'py>(
    py: Python<'py>,
    value: &Bound<'py, PyAny>,
    mapping: &Bound<'py, PyAny>,
    intent: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    if !value.is_instance(mapping)? {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Saga sacrifice replacement identity is closed",
        ));
    }
    let actual = py.import("builtins")?.getattr("set")?.call1((value,))?;
    if actual.ne(PySet::new(
        py,
        ["actor", "stack_ref", "source_object_id", "source_identity"],
    )?)? {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Saga sacrifice replacement identity is closed",
        ));
    }
    let kwargs = py.import("builtins")?.getattr("dict")?.call1((value,))?;
    intent
        .call((), Some(kwargs.cast::<PyDict>()?))?
        .call_method0("identity")
}

#[pyfunction]
fn c10_saga_execute_source<'py>(
    py: Python<'py>,
    host: &Bound<'py, PyAny>,
    intent: &Bound<'py, PyAny>,
    runtime: &Bound<'py, PyAny>,
    dependencies: &Bound<'py, PyAny>,
    error_type: &Bound<'py, PyAny>,
) -> PyResult<()> {
    let mut item = py.None().into_bound(py);
    for entry in host.getattr("state")?.getattr("stack")?.try_iter()? {
        let entry = entry?;
        if entry.getattr("ref")?.eq(intent.getattr("stack_ref")?)? {
            item = entry;
            break;
        }
    }
    let program = if item.is_none() {
        py.None().into_bound(py)
    } else {
        host.getattr("semantics")?
            .call_method1("get", (item.getattr("semantic_key")?,))?
    };
    let kinds = PySet::new(py, ["triggered_ability", "triggered_ability_copy"])?;
    let valid = if item.is_none() {
        false
    } else {
        kinds.contains(item.getattr("kind")?)?
            && !item.getattr("controller")?.ne(intent.getattr("actor")?)?
            && !item
                .getattr("source_object_id")?
                .ne(intent.getattr("source_object_id")?)?
            && !item
                .getattr("context")?
                .call_method1("get", ("source_logical_object_id",))?
                .ne(intent.getattr("source_identity")?)?
            && item
                .getattr("context")?
                .call_method1("get", ("currently_resolving",))?
                .is(&py.import("builtins")?.getattr("True")?)
            && !program.is_none()
            && host
                .call_method1("semantic_program_is_current_trusted", (&program,))?
                .is_truthy()?
            && runtime.call1((&program,))?.is_truthy()?
            && py
                .import("builtins")?
                .getattr("set")?
                .call1((dependencies,))?
                .call_method1(
                    "issubset",
                    (py.import("builtins")?
                        .getattr("set")?
                        .call1((program.getattr("capability_dependencies")?,))?,),
                )?
                .is_truthy()?
    };
    if !valid {
        return Err(PyErr::from_value(error_type.call1((
            "The Saga sacrifice lost its trusted original chapter",
        ))?));
    }
    Ok(())
}

#[pyfunction]
fn c10_saga_execute_card<'py>(
    py: Python<'py>,
    host: &Bound<'py, PyAny>,
    intent: &Bound<'py, PyAny>,
    enough: &Bound<'py, PyAny>,
    prohibited: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let card = host
        .getattr("state")?
        .getattr("cards")?
        .call_method1("get", (intent.getattr("source_object_id")?,))?;
    if !enough
        .call1((host, intent.getattr("actor")?))?
        .is_truthy()?
        || card.is_none()
        || card.getattr("zone")?.ne("battlefield")?
        || card.getattr("phased_out")?.is_truthy()?
        || card.getattr("controller")?.ne(intent.getattr("actor")?)?
        || card
            .getattr("logical_object_id")?
            .ne(intent.getattr("source_identity")?)?
        || prohibited
            .call1((host.getattr("state")?, &card))?
            .is_truthy()?
    {
        return Ok(py.None().into_bound(py));
    }
    Ok(card)
}

#[pyfunction]
fn c10_saga_committed_result<'py>(
    py: Python<'py>,
    attempt: &Bound<'py, PyAny>,
    intent: &Bound<'py, PyAny>,
    dragon: &Bound<'py, PyAny>,
    frozen: &Bound<'py, PyAny>,
    followup: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    if attempt.is_none() {
        return followup.call1((PyTuple::empty(py),));
    }
    let reward = py
        .import("builtins")?
        .getattr("dict")?
        .call1((dragon.call0()?,))?;
    reward.set_item("controller", intent.getattr("actor")?)?;
    let effects = PyTuple::new(py, [frozen.call1((reward,))?])?;
    followup.call1((effects,))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(c10_shrine_reveal_effect, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_reveal_template, module)?)?;
    module.add_function(wrap_pyfunction!(
        c10_single_effect_node_dependencies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        c10_shrine_reveal_program_required,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_reveal_carrier_valid, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_choice_header, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_selected_valid, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_current_row_valid, module)?)?;
    module.add_function(wrap_pyfunction!(
        c10_shrine_selected_reference_valid,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_response_valid, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_entry_envelope_valid, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_initial_fields_valid, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_is_entry_phase, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_should_offer, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_is_decline, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_shuffle_effect, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_refs, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_reveal_intents, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_entry_intent, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_choice_projection, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_selected_continuation, module)?)?;
    module.add_function(wrap_pyfunction!(c10_shrine_entry_continuation, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_return_effect, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_return_schema, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_return_template, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_return_node_dependencies, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_return_schema_matches, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_return_runtime, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_return_bind_scope, module)?)?;
    module.add_function(wrap_pyfunction!(c10_treasure_saga_dragon, module)?)?;
    module.add_function(wrap_pyfunction!(c10_treasure_saga_effects, module)?)?;
    module.add_function(wrap_pyfunction!(c10_treasure_saga_template, module)?)?;
    module.add_function(wrap_pyfunction!(
        c10_treasure_saga_node_dependencies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(c10_treasure_saga_carrier_valid, module)?)?;
    module.add_function(wrap_pyfunction!(c10_treasure_saga_choice_valid, module)?)?;
    module.add_function(wrap_pyfunction!(c10_treasure_saga_bind, module)?)?;
    module.add_function(wrap_pyfunction!(c10_treasure_saga_enough, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_intent_init, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_intent_identity, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_intent_decode, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_execute_source, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_execute_card, module)?)?;
    module.add_function(wrap_pyfunction!(c10_saga_committed_result, module)?)?;
    Ok(())
}
