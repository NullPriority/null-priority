//! Portable validation and comparison for relative-power target values.
use np_python_bridge::python_scalar_bridge::{Value, attr, exact_fields, exact_int, fields, get, map, truth};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PySet, PyString};

const MODULE: &str = "quorune.relative_power_target";
const LESS: &str = "power_less_than_source";
const GREATER: &str = "power_greater_than_source";
const MANA_LT: &str = "mana_value_less_than_source_power";
const MANA_LE: &str = "mana_value_at_most_source_power";
fn error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, MODULE, "RelativePowerTargetError").and_then(|cls| cls.call1((message,))) {
        Ok(instance) => PyErr::from_value(instance),
        Err(_) => PyValueError::new_err(message.to_owned()),
    }
}
fn identity(value: &Value<'_>, message: &str) -> PyResult<()> {
    if !value.get_type().is(&value.py().get_type::<PyString>()) || !truth(value)? {
        return Err(error(value.py(), message));
    }
    Ok(())
}
fn maybe_integer(value: &Value<'_>, message: &str) -> PyResult<()> {
    if !value.is_none() && !value.get_type().is(&value.py().get_type::<PyInt>()) {
        return Err(error(value.py(), message));
    }
    Ok(())
}
fn source_validate(
    object: &Value<'_>,
    logical: &Value<'_>,
    reference: &Value<'_>,
    power: &Value<'_>,
) -> PyResult<()> {
    identity(
        object,
        "Relative-power source object ID must be a nonempty string",
    )?;
    identity(
        logical,
        "Relative-power source logical identity must be a nonempty string",
    )?;
    identity(
        reference,
        "Relative-power source reference must be a nonempty string",
    )?;
    maybe_integer(
        power,
        "Relative-power source power must be an exact integer or null",
    )
}
fn departure_validate(
    object: &Value<'_>,
    logical: &Value<'_>,
    power: &Value<'_>,
    phased: &Value<'_>,
) -> PyResult<()> {
    if !phased.get_type().is(&phased.py().get_type::<PyBool>()) {
        return Err(error(phased.py(), "Departure phasing must be a boolean"));
    }
    identity(
        object,
        "Departing source object ID must be a nonempty string",
    )?;
    identity(
        logical,
        "Departing source logical identity must be a nonempty string",
    )?;
    maybe_integer(
        power,
        "Departing source power must be an exact integer or null",
    )
}
fn condition_validate(version: &Value<'_>, kind: &Value<'_>, source: &Value<'_>) -> PyResult<()> {
    let py = version.py();
    if !exact_int(version, 1)? {
        return Err(error(
            py,
            "Unsupported relative-power target schema version",
        ));
    }
    if !kind.get_type().is(&py.get_type::<PyString>())
        || !(kind.eq(LESS)? || kind.eq(GREATER)? || kind.eq(MANA_LT)? || kind.eq(MANA_LE)?)
    {
        return Err(error(py, "Unsupported relative-power target condition"));
    }
    if !source.is_instance(&attr(py, MODULE, "RelativePowerSourceSnapshot")?)? {
        return Err(error(
            py,
            "Relative-power conditions require a typed source snapshot",
        ));
    }
    Ok(())
}
fn source_dict<'py>(source: &Value<'py>) -> PyResult<Value<'py>> {
    let py = source.py();
    Ok(fields!(py,"object_id"=>source.getattr("object_id")?,"logical_object_id"=>source.getattr("logical_object_id")?,
        "reference"=>source.getattr("reference")?,"last_known_power"=>source.getattr("last_known_power")?).into_any())
}
fn from_source<'py>(cls: &Value<'py>, raw: &Value<'py>) -> PyResult<Value<'py>> {
    if !map(raw)?
        || !exact_fields(
            raw,
            &[
                "object_id",
                "logical_object_id",
                "reference",
                "last_known_power",
            ],
        )?
    {
        return Err(error(
            raw.py(),
            "Relative-power source snapshots have a closed schema",
        ));
    }
    let kwargs = raw
        .py()
        .import("builtins")?
        .getattr("dict")?
        .call1((raw,))?
        .cast_into::<pyo3::types::PyDict>()?;
    cls.call((), Some(&kwargs))
}
fn condition_dict<'py>(condition: &Value<'py>) -> PyResult<Value<'py>> {
    let py = condition.py();
    Ok(fields!(py,"schema_version"=>condition.getattr("schema_version")?,"kind"=>condition.getattr("kind")?,
        "source"=>condition.getattr("source")?.call_method0("to_dict")?).into_any())
}
fn from_condition<'py>(cls: &Value<'py>, raw: &Value<'py>) -> PyResult<Value<'py>> {
    let py = raw.py();
    if !map(raw)? || !exact_fields(raw, &["schema_version", "kind", "source"])? {
        return Err(error(
            py,
            "Relative-power target conditions have a closed schema",
        ));
    }
    let source = get(raw, "source")?;
    if !map(&source)? {
        return Err(error(py, "Relative-power target source must be an object"));
    }
    let source = from_source(&attr(py, MODULE, "RelativePowerSourceSnapshot")?, &source)?;
    cls.call((),Some(&fields!(py,"schema_version"=>get(raw,"schema_version")?,"kind"=>get(raw,"kind")?,"source"=>source)))
}
fn selected_power<'py>(
    source: &Value<'py>,
    current: &Value<'py>,
    use_last: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = source.py();
    maybe_integer(
        current,
        "Relative-power comparisons require exact integer power",
    )?;
    if !use_last.get_type().is(&py.get_type::<PyBool>()) {
        return Err(error(py, "Relative-power LKI selection must be a boolean"));
    }
    if truth(use_last)? {
        source.getattr("last_known_power")
    } else {
        Ok(current.clone())
    }
}
fn permits<'py>(
    condition: &Value<'py>,
    target: &Value<'py>,
    current: &Value<'py>,
    use_last: &Value<'py>,
) -> PyResult<bool> {
    let py = target.py();
    let kind = condition.getattr("kind")?;
    if !(kind.eq(LESS)? || kind.eq(GREATER)?) || !target.get_type().is(&py.get_type::<PyInt>()) {
        return Err(error(
            py,
            "Relative-power comparisons require exact integer power",
        ));
    }
    let source = selected_power(&condition.getattr("source")?, current, use_last)?;
    if source.is_none() {
        // CR 107.2: this new greater-than condition uses zero when the
        // represented source has no power. Preserve the older less-than
        // condition's historical unavailable-value behavior.
        return if kind.eq(GREATER)? {
            target.gt(0)
        } else {
            Ok(false)
        };
    }
    if kind.eq(LESS)? {
        target.lt(source)
    } else {
        target.gt(source)
    }
}
fn permits_mana<'py>(
    condition: &Value<'py>,
    value: &Value<'py>,
    current: &Value<'py>,
    use_last: &Value<'py>,
) -> PyResult<bool> {
    let py = value.py();
    let kind = condition.getattr("kind")?;
    if !(kind.eq(MANA_LT)? || kind.eq(MANA_LE)?)
        || !(value.get_type().is(&py.get_type::<PyInt>())
            || value.get_type().is(&py.get_type::<PyFloat>()))
        || value.lt(0)?
        || !value.lt(py.import("builtins")?.getattr("float")?.call1(("inf",))?)?
    {
        return Err(error(
            py,
            "A relative mana-value comparison needs a finite mana value",
        ));
    }
    let mut source = selected_power(&condition.getattr("source")?, current, use_last)?;
    if source.is_none() {
        source = 0i64.into_pyobject(py)?.into_any();
    }
    if kind.eq(MANA_LT)? {
        value.lt(source)
    } else {
        value.le(source)
    }
}
fn bound<'py>(predicate: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = predicate.py();
    let condition = from_condition(&attr(py, MODULE, "RelativePowerTargetCondition")?, value)?;
    if !condition.getattr("kind")?.eq(predicate)? {
        return Err(error(py, "Relative-power target predicate changed"));
    }
    Ok(condition)
}
fn condition_id<'py>(condition: &Value<'py>) -> PyResult<Value<'py>> {
    let source = condition.getattr("source")?;
    np_python_bridge::python_scalar_bridge::tuple(
        condition.py(),
        &[
            source.getattr("object_id")?,
            source.getattr("logical_object_id")?,
        ],
    )
}
fn target_conditions<'py>(context: &Value<'py>, predicates: &Value<'py>) -> PyResult<Value<'py>> {
    let py = context.py();
    let rows = PyList::empty(py);
    if !map(context)? {
        return Ok(rows.into_any());
    }
    let schema = get(context, "target_schema_override")?;
    if !map(&schema)? {
        return Ok(rows.into_any());
    }
    let groups = get(&schema, "groups")?;
    if !np_python_bridge::python_scalar_bridge::sequence(&groups) {
        return Ok(rows.into_any());
    }
    for (index, value) in groups.try_iter()?.enumerate() {
        let group = value?;
        if map(&group)? {
            let predicate = get(&group, "predicate")?;
            if predicates.contains(&predicate)? {
                rows.append((
                    index,
                    bound(&predicate, &get(&group, "resolution_condition")?)?,
                ))?;
            }
        }
    }
    Ok(rows.into_any())
}
fn departure_context<'py>(
    context: &Value<'py>,
    by_identity: &Value<'py>,
    predicates: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = context.py();
    let results = target_conditions(context, predicates)?;
    let mut groups = None;
    let mut schema = None;
    for row in results.try_iter()? {
        let row = row?;
        let index = row.get_item(0)?.extract::<usize>()?;
        let condition = row.get_item(1)?;
        let departure = by_identity.call_method1("get", (condition_id(&condition)?,))?;
        if departure.is_none() {
            continue;
        }
        let mana = attr(py, MODULE, "MANA_VALUE_POWER_PREDICATES")?;
        if truth(&departure.getattr("phased_out")?)? && mana.contains(condition.getattr("kind")?)? {
            continue;
        }
        if groups.is_none() {
            let original = get(context, "target_schema_override")?;
            groups = Some(
                py.import("builtins")?
                    .getattr("list")?
                    .call1((get(&original, "groups")?,))?
                    .cast_into::<PyList>()?,
            );
            schema = Some(original);
        }
        let replacement = py.import("dataclasses")?.getattr("replace")?;
        let updated_source = replacement.call(
            (condition.getattr("source")?,),
            Some(&fields!(py,
            "last_known_power"=>departure.getattr("last_known_power")?)),
        )?;
        let updated =
            replacement.call((&condition,), Some(&fields!(py,"source"=>updated_source)))?;
        let list = groups
            .as_ref()
            .ok_or_else(|| error(py, "Relative-power target groups are unavailable"))?;
        let group = py
            .import("builtins")?
            .getattr("dict")?
            .call1((list.get_item(index)?,))?;
        group.set_item("resolution_condition", updated.call_method0("to_dict")?)?;
        list.set_item(index, group)?;
    }
    let Some(groups) = groups else {
        return Ok(py.None().into_bound(py));
    };
    let schema = py.import("builtins")?.getattr("dict")?.call1((
        schema.ok_or_else(|| error(py, "Relative-power target schema is unavailable"))?,
    ))?;
    schema.set_item("groups", groups)?;
    let result = py.import("builtins")?.getattr("dict")?.call1((context,))?;
    result.set_item("target_schema_override", schema)?;
    Ok(result)
}
fn departure_identities<'py>(departures: &Value<'py>) -> PyResult<Value<'py>> {
    let py = departures.py();
    let cls = attr(py, MODULE, "RelativePowerDepartureSnapshot")?;
    let result = PyDict::new(py);
    for value in departures.try_iter()? {
        let value = value?;
        if !value.is_instance(&cls)? {
            return Err(error(
                py,
                "Relative-power departures require typed snapshots",
            ));
        }
        let key = (
            value.getattr("object_id")?,
            value.getattr("logical_object_id")?,
        );
        if result.contains(&key)? {
            return Err(error(
                py,
                "Relative-power departure identities must be unique",
            ));
        }
        result.set_item(key, value)?;
    }
    Ok(result.into_any())
}
fn stack_updates<'py>(
    items: &Value<'py>,
    identities: &Value<'py>,
    predicates: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = items.py();
    let out = PyList::empty(py);
    for value in items.try_iter()? {
        let item = value?;
        let context = py.import("builtins")?.getattr("getattr")?.call1((
            &item,
            "context",
            PyDict::new(py),
        ))?;
        let context = departure_context(&context, identities, predicates)?;
        if !context.is_none() {
            out.append((item, context))?;
        }
    }
    Ok(out.into_any())
}
fn source_identities<'py>(items: &Value<'py>, predicates: &Value<'py>) -> PyResult<Value<'py>> {
    let py = items.py();
    let out = PySet::empty(py)?;
    for value in items.try_iter()? {
        let item = value?;
        let context = py.import("builtins")?.getattr("getattr")?.call1((
            &item,
            "context",
            PyDict::new(py),
        ))?;
        for row in target_conditions(&context, predicates)?.try_iter()? {
            out.add(condition_id(&row?.get_item(1)?)?)?;
        }
    }
    py.import("builtins")?.getattr("frozenset")?.call1((out,))
}
#[pyclass(frozen)]
pub struct RelativePowerRules;
#[pymethods]
impl RelativePowerRules {
    #[staticmethod]
    fn source_validate(
        object: &Bound<'_, PyAny>,
        logical: &Bound<'_, PyAny>,
        reference: &Bound<'_, PyAny>,
        power: &Bound<'_, PyAny>,
    ) -> PyResult<()> {
        source_validate(object, logical, reference, power)
    }
    #[staticmethod]
    fn departure_validate(
        object: &Bound<'_, PyAny>,
        logical: &Bound<'_, PyAny>,
        power: &Bound<'_, PyAny>,
        phased: &Bound<'_, PyAny>,
    ) -> PyResult<()> {
        departure_validate(object, logical, power, phased)
    }
    #[staticmethod]
    fn condition_validate(
        version: &Bound<'_, PyAny>,
        kind: &Bound<'_, PyAny>,
        source: &Bound<'_, PyAny>,
    ) -> PyResult<()> {
        condition_validate(version, kind, source)
    }
    #[staticmethod]
    fn source_dict<'py>(source: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        source_dict(source)
    }
    #[staticmethod]
    fn from_source<'py>(
        cls: &Bound<'py, PyAny>,
        raw: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        from_source(cls, raw)
    }
    #[staticmethod]
    fn condition_dict<'py>(condition: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        condition_dict(condition)
    }
    #[staticmethod]
    fn from_condition<'py>(
        cls: &Bound<'py, PyAny>,
        raw: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        from_condition(cls, raw)
    }
    #[staticmethod]
    fn permits<'py>(
        condition: &Bound<'py, PyAny>,
        target: &Bound<'py, PyAny>,
        current: &Bound<'py, PyAny>,
        use_last: &Bound<'py, PyAny>,
    ) -> PyResult<bool> {
        permits(condition, target, current, use_last)
    }
    #[staticmethod]
    fn permits_mana<'py>(
        condition: &Bound<'py, PyAny>,
        value: &Bound<'py, PyAny>,
        current: &Bound<'py, PyAny>,
        use_last: &Bound<'py, PyAny>,
    ) -> PyResult<bool> {
        permits_mana(condition, value, current, use_last)
    }
    #[staticmethod]
    fn selected_power<'py>(
        source: &Bound<'py, PyAny>,
        current: &Bound<'py, PyAny>,
        use_last: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        selected_power(source, current, use_last)
    }
    #[staticmethod]
    fn bound<'py>(
        predicate: &Bound<'py, PyAny>,
        value: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        bound(predicate, value)
    }
    #[staticmethod]
    fn condition_id<'py>(condition: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        condition_id(condition)
    }
    #[staticmethod]
    fn target_conditions<'py>(
        context: &Bound<'py, PyAny>,
        predicates: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        target_conditions(context, predicates)
    }
    #[staticmethod]
    fn departure_context<'py>(
        context: &Bound<'py, PyAny>,
        identities: &Bound<'py, PyAny>,
        predicates: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        departure_context(context, identities, predicates)
    }
    #[staticmethod]
    fn departure_identities<'py>(departures: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        departure_identities(departures)
    }
    #[staticmethod]
    fn stack_updates<'py>(
        items: &Bound<'py, PyAny>,
        identities: &Bound<'py, PyAny>,
        predicates: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        stack_updates(items, identities, predicates)
    }
    #[staticmethod]
    fn source_identities<'py>(
        items: &Bound<'py, PyAny>,
        predicates: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        source_identities(items, predicates)
    }
}
