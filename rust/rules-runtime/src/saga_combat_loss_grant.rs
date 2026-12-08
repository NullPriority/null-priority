//! Closed printed Saga activation and combat-loss grant envelopes.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyInt, PyString};

type Object<'py> = Bound<'py, PyAny>;
const OLD: &str = r#"This Saga gains "(?P<activation>[^"\n]+)"\.?"#;
const COMBAT: &str = r#"This creature gains "(?P<activation>[^"\n]+)"\.?"#;
const LABELLED: &str = r"(?:[A-Za-z][A-Za-z0-9 ,'-]*\s+—\s+)?(?P<body>This creature gains .+)";
const CHILD: &str =
    "Whenever this creature deals combat damage to a player, that player loses the game.";

fn fullmatch<'py>(regex: &Object<'py>, pattern: &str, body: &str) -> PyResult<Object<'py>> {
    regex.call_method1("fullmatch", (pattern, body, regex.getattr("I")?))
}

#[pyfunction]
fn native_saga_grant_quote(body: &str, regex: &Object<'_>) -> PyResult<Option<(i64, String)>> {
    let old = fullmatch(regex, OLD, body)?;
    if !old.is_none() {
        return Ok(Some((2, old.get_item("activation")?.extract()?)));
    }
    let labelled = fullmatch(regex, LABELLED, body)?;
    if labelled.is_none() {
        return Ok(None);
    }
    let content = labelled.get_item("body")?.extract::<String>()?;
    let observed = fullmatch(regex, COMBAT, &content)?;
    if observed.is_none() {
        return Ok(None);
    }
    let quote = observed.get_item("activation")?.extract::<String>()?;
    Ok(quote.eq_ignore_ascii_case(CHILD).then_some((3, quote)))
}

#[pyfunction]
fn native_validate_saga_grant_structure(effect: &Object<'_>, resolved: bool) -> PyResult<i64> {
    let invalid = || {
        PyValueError::new_err(
            "A chapter grant requires one typed ability and its original battlefield source.",
        )
    };
    let get = |key| effect.call_method1("get", (key,));
    let version = get("schema_version")?;
    let code = version.extract::<i64>().map_err(|_| invalid())?;
    if effect.len()? != 4
        || !effect.contains("source")?
        || !effect.contains("fragment")?
        || !get("op")?.eq("grant_ability_fragment")?
        || !version.is_exact_instance_of::<PyInt>()
        || !matches!(code, 2 | 3)
    {
        return Err(invalid());
    }
    let source = get("source")?;
    if resolved {
        if !source.is_none()
            && (!source.is_exact_instance_of::<PyString>()
                || !source
                    .extract::<String>()
                    .is_ok_and(|value| !value.is_empty() && !value.starts_with('$')))
        {
            return Err(PyValueError::new_err(
                "The original battlefield source must be a resolved reference.",
            ));
        }
    } else if !source.eq("$source.zone_object")? {
        return Err(PyValueError::new_err(
            "A chapter may grant abilities only to its original battlefield source.",
        ));
    }
    Ok(code)
}

#[pyfunction]
fn native_saga_combat_loss_label(label: &str) -> bool {
    label.eq_ignore_ascii_case(CHILD)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_saga_grant_quote, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_validate_saga_grant_structure,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_saga_combat_loss_label, module)?)?;
    Ok(())
}
