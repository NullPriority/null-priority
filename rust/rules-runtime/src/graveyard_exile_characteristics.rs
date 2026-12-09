//! Characteristics defined by cards exiled with the source's activated ability.

use pyo3::prelude::*;
use pyo3::types::PyDict;

#[pyfunction]
fn is_linked_graveyard_count_definition(text: &str, source_name: &str) -> bool {
    text.trim().replace('’', "'").eq_ignore_ascii_case(&format!(
        "{source_name}'s power and toughness are each equal to the number of cards exiled with it."
    ))
}

#[pyfunction]
fn is_linked_graveyard_count_producer(cost: &str, body: &str) -> bool {
    cost == "{T}"
        && body
            .trim()
            .eq_ignore_ascii_case("Exile up to two target cards from a single graveyard.")
}

#[pyfunction]
fn linked_graveyard_characteristic_count(
    host: &Bound<'_, PyAny>,
    card: &Bound<'_, PyAny>,
    pair: &str,
) -> PyResult<usize> {
    let py = host.py();
    let identity = py
        .import("quorune.continuous_effect_model")?
        .getattr("ContinuousObjectIdentity")?
        .call1((
            card.getattr("object_id")?,
            card.getattr("logical_object_id")?,
        ))?;
    let binding = linked_graveyard_count_binding(card, pair)?;
    let kwargs = PyDict::new(py);
    kwargs.set_item("source", identity)?;
    kwargs.set_item("ability_pair", binding)?;
    py.import("quorune.linked_ability_exile_state")?
        .getattr("current_linked_ability_exile")?
        .call((host,), Some(&kwargs))?
        .len()
}

#[pyfunction]
fn linked_graveyard_count_binding(card: &Bound<'_, PyAny>, pair: &str) -> PyResult<String> {
    let py = card.py();
    let source_pair = py
        .import("quorune.rules.linked_exile_activations")?
        .getattr("source_pair")?
        .call1((card, pair))?;
    let digest: String = py
        .import("hashlib")?
        .getattr("sha256")?
        .call1((source_pair.call_method0("encode")?,))?
        .call_method0("hexdigest")?
        .extract()?;
    Ok(format!("ability-exile:{}", &digest[..24]))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        is_linked_graveyard_count_definition,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        is_linked_graveyard_count_producer,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        linked_graveyard_characteristic_count,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(linked_graveyard_count_binding, module)?)?;
    Ok(())
}
