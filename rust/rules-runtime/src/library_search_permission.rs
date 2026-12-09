//! Applicability of a search prohibition to the controller of the resolving effect.

use pyo3::prelude::*;
use pyo3::types::PyBool;

#[pyfunction]
fn is_controller_search_prohibition(text: &str) -> bool {
    text.trim_end_matches('.').replace('’', "'").eq_ignore_ascii_case(
        "Spells and abilities your opponents control can't cause their controller to search their library",
    )
}

#[pyfunction]
fn prohibits_resolving_controller_search(
    stack: &Bound<'_, PyAny>,
    searcher: &str,
    library_owner: &str,
) -> PyResult<bool> {
    if searcher != library_owner {
        return Ok(false);
    }
    for item in stack.try_iter()? {
        let item = item?;
        let resolving = item
            .getattr("context")?
            .call_method1("get", ("currently_resolving",))?;
        if resolving.is_exact_instance_of::<PyBool>() && resolving.is_truthy()? {
            let kind = item.getattr("kind")?.extract::<String>()?;
            return Ok(matches!(
                kind.as_str(),
                "spell"
                    | "spell_copy"
                    | "activated_ability"
                    | "activated_ability_copy"
                    | "triggered_ability"
                    | "triggered_ability_copy"
            ) && item.getattr("controller")?.eq(searcher)?);
        }
    }
    Ok(false)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(is_controller_search_prohibition, module)?)?;
    module.add_function(wrap_pyfunction!(
        prohibits_resolving_controller_search,
        module
    )?)?;
    Ok(())
}
