use pyo3::prelude::*;
use pyo3::types::PyModule;
use std::collections::HashSet;
#[pyfunction]
fn native_borg_assimilation_text(text: &str) -> bool {
    text.to_lowercase()
        == "assimilate a creature card exiled with it. if you can't, exile up to one target creature."
}
#[pyfunction]
fn native_borg_assimilation_line(text: &str) -> bool {
    text.to_lowercase()
        == "whenever this spacecraft enters or attacks, assimilate a creature card exiled with it. if you can't, exile up to one target creature."
}
#[pyfunction]
fn native_borg_entry_line(type_line: &str, retained_noncreature_subtypes: Vec<String>) -> String {
    let (left, right) = type_line
        .split_once('—')
        .or_else(|| type_line.split_once(" – "))
        .unwrap_or((type_line, ""));
    let mut words: Vec<String> = left.split_whitespace().map(str::to_owned).collect();
    if !words.iter().any(|v| v.eq_ignore_ascii_case("artifact")) {
        words.push("Artifact".into());
    }
    if !words.iter().any(|v| v.eq_ignore_ascii_case("creature")) {
        words.push("Creature".into());
    }
    let retained: HashSet<_> = retained_noncreature_subtypes
        .into_iter()
        .map(|v| v.to_lowercase())
        .collect();
    let mut suffix: Vec<String> = right
        .split_whitespace()
        .filter(|v| retained.contains(&v.to_lowercase()))
        .map(str::to_owned)
        .collect();
    if !suffix.iter().any(|v| v.eq_ignore_ascii_case("borg")) {
        suffix.push("Borg".into());
    }
    format!("{} — {}", words.join(" "), suffix.join(" "))
}
#[pyfunction]
fn native_borg_choice_route(linked_count: usize, target_count: usize) -> Option<u8> {
    if target_count > 1 {
        return None;
    }
    Some(if linked_count == 0 {
        0
    } else if linked_count == 1 {
        1
    } else {
        2
    })
}
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_borg_assimilation_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_borg_entry_line, module)?)?;
    module.add_function(wrap_pyfunction!(native_borg_assimilation_line, module)?)?;
    module.add_function(wrap_pyfunction!(native_borg_choice_route, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn choice_is_mandatory_when_linked_cards_exist() {
        assert_eq!(native_borg_choice_route(0, 1), Some(0));
        assert_eq!(native_borg_choice_route(1, 0), Some(1));
        assert_eq!(native_borg_choice_route(2, 1), Some(2));
        assert_eq!(native_borg_choice_route(0, 2), None);
    }
}
