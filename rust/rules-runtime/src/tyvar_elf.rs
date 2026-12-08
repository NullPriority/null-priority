use pyo3::prelude::*;
use pyo3::types::PyModule;
#[pyfunction]
fn native_tyvar_elf_plus(text: &str) -> bool {
    text.to_lowercase()
        == "put a +1/+1 counter on up to one target elf. untap it. it gains deathtouch until end of turn."
}
#[pyfunction]
fn native_tyvar_elf_emblem(text: &str) -> bool {
    text.to_lowercase()
        == "whenever you cast an elf spell, it gains haste until end of turn and you draw two cards."
}
#[pyfunction]
fn native_optional_elf_stage(stage: &str) -> Option<(u8, String)> {
    match stage {
        "counter" => Some((0, "untap".to_owned())),
        "untap" => Some((1, "keyword".to_owned())),
        "keyword" => Some((2, "keyword".to_owned())),
        _ => None,
    }
}
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_tyvar_elf_plus, module)?)?;
    module.add_function(wrap_pyfunction!(native_tyvar_elf_emblem, module)?)?;
    module.add_function(wrap_pyfunction!(native_optional_elf_stage, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn optional_elf_stages_are_ordered() {
        assert_eq!(
            native_optional_elf_stage("counter"),
            Some((0, "untap".into()))
        );
        assert_eq!(
            native_optional_elf_stage("untap"),
            Some((1, "keyword".into()))
        );
        assert_eq!(native_optional_elf_stage("invalid"), None);
    }
}
