use pyo3::prelude::*;
use pyo3::types::PyModule;

const EXILE: &str = r"Exile target artifact or creature\. Create X (?P<definition>1/1 colorless [A-Za-z]+ artifact) creature tokens, where X is that permanent['’]s mana value\.";
const DESTROY: &str = r"Destroy target (?P<nonblack>nonblack )?(?P<kind>artifact|enchantment|creature)\.(?P<regeneration> It can['’]t be regenerated\.)? Create X (?P<definition>[^.,]+) creature tokens, where X is that (?P=kind)['’]s mana value\.";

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
    let kind = destruction
        .get_item("kind")?
        .extract::<String>()?
        .to_ascii_lowercase();
    let nonblack = !destruction.get_item("nonblack")?.is_none();
    let prohibited = !destruction.get_item("regeneration")?.is_none();
    if nonblack != (kind == "creature") || (nonblack && !prohibited) {
        return Ok(None);
    }
    let qualifier = if nonblack { "nonblack " } else { "" };
    let mut prefix = format!("Destroy target {qualifier}{kind}.");
    if prohibited {
        prefix.push_str(" It can't be regenerated.");
    }
    Ok(Some((
        prefix,
        destruction.get_item("definition")?.extract()?,
    )))
}

/// Split a single original-object removal and its inclusive mana-value check.
/// Both leaves are still subject to the regular component compiler.
#[pyfunction]
fn native_removal_value_threshold(text: &str) -> Option<(String, u8, String)> {
    let (prefix, condition) = text.split_once(". If ")?;
    if prefix.contains('.')
        || !["Destroy target ", "Exile target ", "Return target "]
            .iter()
            .any(|start| prefix.starts_with(start))
    {
        return None;
    }
    let threshold = [
        "it had mana value ",
        "that permanent had mana value ",
        "its mana value was ",
        "its mana value is ",
        "that permanent's mana value was ",
        "that permanent’s mana value was ",
    ]
    .iter()
    .find_map(|start| condition.strip_prefix(start))?;
    let (number, result) = threshold.split_once(" or less, ")?;
    let maximum = match number.as_bytes() {
        [n @ b'1'..=b'4'] => n - b'0',
        _ => return None,
    };
    // A quoted ability on a token is parsed by its owner before this step.
    let mut body = result.to_owned();
    if body.ends_with(" creature token") {
        body.push('.');
    }
    if !body.ends_with('.') || body.len() < 2 {
        return None;
    }
    body.get_mut(..1)?.make_ascii_uppercase();
    Some((format!("{prefix}."), maximum, body))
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
    module.add_function(wrap_pyfunction!(native_removal_value_threshold, module)?)?;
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
