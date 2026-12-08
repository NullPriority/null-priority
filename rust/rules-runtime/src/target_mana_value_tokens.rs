use pyo3::prelude::*;
use pyo3::types::PyModule;

const EXILE: &str = r"Exile target artifact or creature\. Create X (?P<definition>1/1 colorless [A-Za-z]+ artifact) creature tokens, where X is that permanent['’]s mana value\.";
const DESTROY: &str = r"Destroy target (?P<kind>artifact|enchantment)\.(?P<regeneration> It can['’]t be regenerated\.)? Create X (?P<definition>[^.,]+) creature tokens, where X is that (?P=kind)['’]s mana value\.";

#[pyfunction]
fn native_target_mana_value_token_grammar(
    text: &str,
    regex: &Bound<'_, PyAny>,
) -> PyResult<Option<(String, String)>> {
    let flags = regex.getattr("I")?;
    let exile = regex.call_method1("fullmatch", (EXILE, text, &flags))?;
    if !exile.is_none() {
        let definition = exile.get_item("definition")?.extract::<String>()?;
        return Ok(Some((
            "Exile target artifact or creature.".into(),
            definition,
        )));
    }
    let destruction = regex.call_method1("fullmatch", (DESTROY, text, flags))?;
    if destruction.is_none() {
        return Ok(None);
    }
    let kind = destruction.get_item("kind")?.extract::<String>()?;
    let mut prefix = format!("Destroy target {}.", kind.to_ascii_lowercase());
    if !destruction.get_item("regeneration")?.is_none() {
        prefix.push_str(" It can't be regenerated.");
    }
    Ok(Some((
        prefix,
        destruction.get_item("definition")?.extract()?,
    )))
}

#[pyfunction]
fn native_target_mana_value_token_definition(type_line: &str, exile: bool) -> bool {
    if exile {
        type_line
            .strip_prefix("Token Artifact Creature — ")
            .is_some_and(|subtype| {
                !subtype.is_empty() && subtype.bytes().all(|c| c.is_ascii_alphabetic())
            })
    } else {
        type_line.starts_with("Token Creature — ")
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_target_mana_value_token_grammar,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_target_mana_value_token_definition,
        module
    )?)?;
    Ok(())
}
