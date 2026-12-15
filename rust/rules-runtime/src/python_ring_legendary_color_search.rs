use crate::ring_legendary_color_search as rules;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyMapping};

fn field<'py>(mapping: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    mapping.call_method1("get", (key,))
}

#[pyfunction]
fn parse_ring_legendary_color_search(text: &str) -> bool {
    rules::ring_legendary_color_search_text(text)
}

#[pyfunction]
fn matches_standalone_ring_temptation(text: &str) -> bool {
    text.strip_suffix('.').unwrap_or(text) == "the ring tempts you"
}

#[pyfunction]
fn other_ring_bearer_draw_source(text: &str) -> Option<&str> {
    const PREFIX: &str = "whenever the ring tempts you, if you chose a creature other than ";
    const SUFFIX: &str = " as your ring-bearer, draw a card.";
    let normalized = text.to_ascii_lowercase();
    if !normalized.starts_with(PREFIX) || !normalized.ends_with(SUFFIX) {
        return None;
    }
    let source = text.get(PREFIX.len()..text.len() - SUFFIX.len())?;
    (!source.is_empty() && source.trim() == source).then_some(source)
}

#[pyfunction]
fn owned_ring_instruction(effect: &Bound<'_, PyAny>, op: &str) -> PyResult<bool> {
    let Ok(mapping) = effect.cast::<PyMapping>() else {
        return Ok(false);
    };
    Ok(mapping.len()? == 2
        && field(effect, "op")?.eq(op)?
        && field(effect, "player")?.eq("$controller")?)
}

#[pyfunction]
fn exact_empty_color_search_selector(value: &Bound<'_, PyAny>, key: &str) -> PyResult<bool> {
    let Ok(mapping) = value.cast::<PyMapping>() else {
        return Ok(false);
    };
    let marker = field(value, key)?;
    Ok(mapping.len()? == 1 && marker.is_exact_instance_of::<PyBool>() && marker.is_truthy()?)
}

#[pyfunction]
fn declared_ring_color_search_version(value: &Bound<'_, PyAny>, marker: &str) -> PyResult<bool> {
    let version = field(value, marker)?;
    Ok(version.is_exact_instance_of::<PyInt>() && version.eq(1)?)
}

#[pyfunction]
fn legendary_color_search_union(rows: &Bound<'_, PyAny>) -> PyResult<Vec<String>> {
    let groups = rows
        .try_iter()?
        .map(|row| row?.getattr("colors")?.extract::<Vec<String>>())
        .collect::<PyResult<Vec<_>>>()?;
    Ok(rules::union_public_colors(groups))
}

#[pyfunction]
fn original_ring_color_search_program(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(program.getattr("event")?.eq("resolve")?
        && program.getattr("active_zone")?.eq("stack")?
        && program.getattr("cost_schema")?.is_none()
        && program.getattr("target_schema")?.is_none()
        && program.getattr("event_condition")?.is_none()
        && !program.getattr("handlers")?.is_truthy()?
        && program.getattr("effects")?.len()? == 2)
}

#[pyfunction]
fn original_ring_color_search_item(item: &Bound<'_, PyAny>) -> PyResult<bool> {
    let phase = field(&item.getattr("context")?, "currently_resolving")?;
    let kind = item.getattr("kind")?;
    Ok((kind.eq("spell")? || kind.eq("spell_copy")?)
        && !item.getattr("targets")?.is_truthy()?
        && phase.is_exact_instance_of::<PyBool>()
        && phase.is_truthy()?)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(parse_ring_legendary_color_search, module)?)?;
    module.add_function(wrap_pyfunction!(
        matches_standalone_ring_temptation,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(other_ring_bearer_draw_source, module)?)?;
    module.add_function(wrap_pyfunction!(owned_ring_instruction, module)?)?;
    module.add_function(wrap_pyfunction!(exact_empty_color_search_selector, module)?)?;
    module.add_function(wrap_pyfunction!(
        declared_ring_color_search_version,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(legendary_color_search_union, module)?)?;
    module.add_function(wrap_pyfunction!(
        original_ring_color_search_program,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(original_ring_color_search_item, module)?)?;
    Ok(())
}
