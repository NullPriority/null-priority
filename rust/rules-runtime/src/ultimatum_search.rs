use pyo3::prelude::*;
use pyo3::types::PyModule;
use std::collections::HashSet;

#[pyfunction]
fn native_ultimatum_search_body(text: &str) -> bool {
    let lower = text.to_lowercase();
    let body = lower
        .strip_suffix(" exile emergent ultimatum.")
        .unwrap_or(&lower);
    body == "search your library for up to three monocolored cards with different names and exile them. an opponent chooses one of those cards. shuffle that card into your library. you may cast the other cards without paying their mana costs."
}

#[pyfunction]
fn native_distinct_monocolored_candidates(rows: Vec<(Vec<String>, Vec<String>)>) -> bool {
    if rows.len() > 3 {
        return false;
    }
    let mut used = HashSet::new();
    for (colors, names) in rows {
        if colors.len() != 1
            || !matches!(colors[0].as_str(), "W" | "U" | "B" | "R" | "G")
            || names.is_empty()
        {
            return false;
        }
        for name in names {
            let normal = name.trim().to_lowercase();
            if normal.is_empty() || !used.insert(normal) {
                return false;
            }
        }
    }
    true
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_ultimatum_search_body, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_distinct_monocolored_candidates,
        module
    )?)?;
    Ok(())
}
