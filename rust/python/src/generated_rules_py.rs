//! Python bindings for `_np_rules_native::generated_rules`.

use pyo3::prelude::*;

#[pyfunction(name = "escape_pointer")]
fn export_escape_pointer(py_value: String) -> Option<String> {
    _np_rules_native::generated_rules::escape_pointer(py_value)
}

#[pyfunction(name = "unescape_pointer")]
fn export_unescape_pointer(py_value: String) -> Option<String> {
    _np_rules_native::generated_rules::unescape_pointer(py_value)
}

#[pyfunction(name = "is_unrestricted_any_output")]
fn export_is_unrestricted_any_output(py_output_text: String) -> Option<bool> {
    _np_rules_native::generated_rules::is_unrestricted_any_output(py_output_text)
}

#[pyfunction(name = "without_parenthetical_reminder")]
fn export_without_parenthetical_reminder(py_text: String) -> Option<String> {
    _np_rules_native::generated_rules::without_parenthetical_reminder(py_text)
}

#[pyfunction(name = "is_standalone_parenthetical_reminder")]
fn export_is_standalone_parenthetical_reminder(py_text: String) -> Option<bool> {
    _np_rules_native::generated_rules::is_standalone_parenthetical_reminder(py_text)
}

pub fn install(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(export_escape_pointer, module)?)?;
    module.add_function(wrap_pyfunction!(export_unescape_pointer, module)?)?;
    module.add_function(wrap_pyfunction!(export_is_unrestricted_any_output, module)?)?;
    module.add_function(wrap_pyfunction!(
        export_without_parenthetical_reminder,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        export_is_standalone_parenthetical_reminder,
        module
    )?)?;
    Ok(())
}
