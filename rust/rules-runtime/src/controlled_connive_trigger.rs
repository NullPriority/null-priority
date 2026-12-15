use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_controlled_creature_connive_payment(text: &str) -> bool {
    text.to_lowercase()
        == "whenever a creature you control connives, you may pay {1}. if you do, create a 2/2 colorless robot villain artifact creature token."
}

#[pyfunction]
fn native_connive_creature_occurrence(controller_matches: bool, types: Vec<String>) -> bool {
    controller_matches
        && types
            .iter()
            .any(|value| value.eq_ignore_ascii_case("creature"))
}

#[pyfunction]
fn native_connive_facts_valid(
    object_id: &str,
    logical: &str,
    reference: &str,
    controller: &str,
    types: Vec<String>,
) -> bool {
    !object_id.is_empty()
        && !logical.is_empty()
        && !reference.is_empty()
        && !controller.is_empty()
        && types.iter().all(|value| !value.is_empty())
        && types.windows(2).all(|pair| pair[0] < pair[1])
}

#[pyfunction]
fn native_discard_batch_damage_text(body: &str) -> bool {
    body.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case("this creature deals that much damage to each opponent.")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_controlled_creature_connive_payment,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_connive_creature_occurrence,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_connive_facts_valid, module)?)?;
    module.add_function(wrap_pyfunction!(native_discard_batch_damage_text, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn occurrence_fact_identity_and_types_are_closed() {
        assert!(native_connive_facts_valid(
            "id",
            "id@1",
            "ref",
            "A",
            vec!["artifact".into(), "creature".into()]
        ));
        assert!(!native_connive_facts_valid(
            "id",
            "id@1",
            "ref",
            "A",
            vec!["creature".into(), "creature".into()]
        ));
        assert!(!native_connive_facts_valid("", "id@1", "ref", "A", vec![]));
    }
}
