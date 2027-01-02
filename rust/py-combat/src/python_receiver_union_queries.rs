use _np_rules_native::battlefield::Plan;
use _np_rules_native::object_query::StaticQuery;
use crate::receiver_union_queries::{self, Receiver};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyTuple};

fn materialize_leaf<'py>(
    plan: Plan,
    tapped: Option<bool>,
    excluded: Option<String>,
    branches: Option<Bound<'py, PyTuple>>,
    constructor: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = constructor.py();
    let fields = PyDict::new(py);
    fields.set_item("zones", PyTuple::new(py, plan.0)?)?;
    for (key, values) in [
        ("types_all", plan.1.0),
        ("types_any", plan.1.1),
        ("subtypes_all", plan.2.0),
        ("subtypes_any", plan.2.1),
        ("supertypes_all", plan.3.0),
        ("colors_all", plan.4.0),
    ] {
        if !values.is_empty() {
            fields.set_item(key, PyTuple::new(py, values)?)?;
        }
    }
    if let Some(tapped) = tapped {
        fields.set_item("tapped", tapped)?;
    }
    if let Some(excluded) = excluded {
        fields.set_item("exclude_ref", excluded)?;
    }
    if let Some(branches) = branches {
        fields.set_item("any_of", branches)?;
    }
    constructor.call((), Some(&fields))
}

fn materialize_query<'py>(
    value: StaticQuery,
    constructor: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let mut branches = Vec::with_capacity(value.receiver_union.len());
    for (plan, excluded) in value.receiver_union {
        branches.push(materialize_leaf(plan, None, excluded, None, constructor)?);
    }
    let branches = (!branches.is_empty())
        .then(|| PyTuple::new(constructor.py(), branches))
        .transpose()?;
    materialize_leaf(
        value.plan,
        value.tapped,
        value.exclude_ref,
        branches,
        constructor,
    )
}

#[pyfunction]
pub fn compile_fixed_receiver_union<'py>(
    subject: &str,
    mount_and_vehicle: Vec<String>,
    subtype: &Bound<'py, PyAny>,
    constructor: &Bound<'py, PyAny>,
    historic_receiver: &Bound<'py, PyAny>,
) -> PyResult<Option<(&'static str, Bound<'py, PyAny>, bool)>> {
    let result = receiver_union_queries::fixed_receiver(subject, &mount_and_vehicle, |word| {
        subtype.call1((word,))?.extract::<Option<String>>()
    })?;
    let Some(result) = result else {
        return Ok(None);
    };
    let query = match result.receiver {
        Receiver::HistoricCreatures => historic_receiver.call0()?,
        Receiver::Query(query) => materialize_query(query, constructor)?,
    };
    let relation = if result.controlled {
        "source_controller"
    } else {
        "any"
    };
    Ok(Some((relation, query, result.exclude_source)))
}

#[pyfunction]
pub fn compile_characteristic_receiver_union<'py>(
    text: &str,
    zone: &str,
    subtype: &Bound<'py, PyAny>,
    constructor: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    receiver_union_queries::characteristic_quantity(text, zone, |word| {
        subtype.call1((word,))?.extract::<Option<String>>()
    })?
    .map(|query| materialize_query(query, constructor))
    .transpose()
}

fn extend_creature_leaf<'py>(
    leaf: Bound<'py, PyAny>,
    replace: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let mut types: Vec<String> = leaf.getattr("types_all")?.extract()?;
    if !types.iter().any(|value| value == "creature") {
        types.push("creature".into());
    }
    let options = PyDict::new(leaf.py());
    options.set_item("types_all", PyTuple::new(leaf.py(), types)?)?;
    replace.call((leaf,), Some(&options))
}

#[pyfunction]
pub fn compile_relative_characteristic_receiver<'py>(
    text: &str,
    compile_descriptor: &Bound<'py, PyAny>,
    replace: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let Some((creatures, body)) = receiver_union_queries::relative_subject(text) else {
        return Ok(None);
    };
    let result = compile_descriptor.call1((body,))?;
    if result.is_none() || result.get_item(1)?.is_truthy()? {
        return Ok(None);
    }
    let query = result.get_item(0)?;
    if !creatures {
        return Ok(Some(query));
    }
    let leaves = query.getattr("any_of")?;
    if !leaves.is_truthy()? {
        return extend_creature_leaf(query, replace).map(Some);
    }
    let modified = leaves
        .try_iter()?
        .map(|leaf| extend_creature_leaf(leaf?, replace))
        .collect::<PyResult<Vec<_>>>()?;
    let options = PyDict::new(query.py());
    options.set_item("any_of", PyTuple::new(query.py(), modified)?)?;
    replace.call((query,), Some(&options)).map(Some)
}
