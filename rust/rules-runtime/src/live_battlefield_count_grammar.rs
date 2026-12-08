//! Closed live battlefield count grammar, independent from fixed query assembly.

use pyo3::prelude::*;
use pyo3::types::PyInt;

type Object<'py> = Bound<'py, PyAny>;
const NUMERIC: &str = r"(?P<other>other )?creatures? you control with (?P<stat>power|toughness) (?P<value>[0-9]+) or (?P<bound>greater|less)";
const COLOR: &str = r"(?P<color>white|blue|black|red|green) creatures? your opponents control";

fn matched<'py>(regex: &Object<'py>, pattern: &str, input: &str) -> PyResult<Object<'py>> {
    regex.call_method1("fullmatch", (pattern, input, regex.getattr("I")?))
}

#[pyfunction]
fn native_live_battlefield_quantity_text(
    value: &str,
    complete: bool,
    regex: &Object<'_>,
) -> PyResult<Option<String>> {
    let text = value.trim().trim_end_matches('.');
    if complete {
        let capture = matched(regex, r"(?:the )?number of (?P<objects>.+)", text)?;
        if capture.is_none() {
            return Ok(None);
        }
        return Ok(Some(capture.get_item("objects")?.extract()?));
    }
    Ok(Some(text.to_owned()))
}

#[pyfunction]
fn native_live_battlefield_quantity_alias(
    text: &str,
    regex: &Object<'_>,
) -> PyResult<Option<&'static str>> {
    let normalized = text.to_lowercase();
    let mode = match normalized.as_str() {
        "permanents you own that your opponents control" => "owned-opponent",
        "unlocked doors among rooms you control" => "unlocked-doors",
        "modified creatures you control other than this creature" => "other-modified",
        "tapped artifacts and/or creatures you control" => "tapped-artifact-or-creature",
        "creature" | "creatures" | "artifact" | "artifacts" | "land" | "lands" | "permanent"
        | "permanents" => "bare",
        _ if !matched(regex, r"creatures? attacking you", text)?.is_none() => {
            "attacking-controller"
        }
        _ => return Ok(None),
    };
    Ok(Some(mode))
}

#[pyfunction]
fn native_live_numeric_creature_quantity<'py>(
    text: &str,
    regex: &Object<'py>,
) -> PyResult<Option<(String, bool, Object<'py>, bool)>> {
    let candidate = matched(regex, NUMERIC, text)?;
    if candidate.is_none() {
        return Ok(None);
    }
    let statistic = candidate
        .get_item("stat")?
        .extract::<String>()?
        .to_ascii_lowercase();
    let at_least = candidate
        .get_item("bound")?
        .extract::<String>()?
        .eq_ignore_ascii_case("greater");
    let value = regex
        .py()
        .get_type::<PyInt>()
        .call1((candidate.get_item("value")?,))?;
    let other = candidate.get_item("other")?.is_truthy()?;
    Ok(Some((statistic, at_least, value, other)))
}

#[pyfunction]
fn native_live_opponent_creature_color(text: &str, regex: &Object<'_>) -> PyResult<Option<String>> {
    let candidate = matched(regex, COLOR, text)?;
    if candidate.is_none() {
        return Ok(None);
    }
    Ok(Some(candidate.get_item("color")?.extract()?))
}

#[pyfunction]
fn native_attack_treasure_damage_result(body: &str) -> Option<&'static str> {
    const RESULT: &str = "deals damage equal to the number of treasures you control to any target.";
    let (source, result) = body.split_once(' ')?;
    if (source.eq_ignore_ascii_case("he") || source.eq_ignore_ascii_case("she"))
        && result.eq_ignore_ascii_case(RESULT)
    {
        return Some("It deals damage equal to the number of Treasures you control to any target.");
    }
    None
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_live_battlefield_quantity_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_live_battlefield_quantity_alias,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_live_numeric_creature_quantity,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_live_opponent_creature_color,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_attack_treasure_damage_result,
        module
    )?)?;
    Ok(())
}
