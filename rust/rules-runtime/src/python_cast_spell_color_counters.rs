use crate::cast_spell_color_counters as rules;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyList, PyString, PyTuple};

fn field<'py>(mapping: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    mapping.call_method1("get", (key,))
}

#[pyfunction]
fn parse_cast_color_counter_subject(text: &str) -> Option<String> {
    let prefix = "whenever you cast a spell, ";
    let (trigger, body) = text.split_at_checked(prefix.len())?;
    if !trigger.eq_ignore_ascii_case(prefix) {
        return None;
    }
    rules::counter_subject(body).map(str::to_owned)
}

#[pyfunction]
fn canonical_cast_spell_colors(value: &Bound<'_, PyAny>) -> PyResult<Vec<String>> {
    let invalid =
        || PyValueError::new_err("Spell color counters require known exact public spell colors");
    if !value.is_instance_of::<PyList>() && !value.is_instance_of::<PyTuple>() {
        return Err(invalid());
    }
    let mut colors = Vec::new();
    for row in value.try_iter()? {
        let row = row?;
        if !row.is_exact_instance_of::<PyString>() {
            return Err(invalid());
        }
        colors.push(row.extract::<String>()?);
    }
    rules::colors(colors).ok_or_else(invalid)
}

#[pyfunction]
fn original_cast_spell_color_program(program: &Bound<'_, PyAny>, multi: bool) -> PyResult<bool> {
    Ok(!multi
        && program.getattr("event")?.eq("spell.cast")?
        && program.getattr("active_zone")?.eq("battlefield")?
        && program.getattr("effects")?.len()? == 1
        && program.getattr("cost_schema")?.is_none()
        && program.getattr("target_schema")?.is_none()
        && !program.getattr("handlers")?.is_truthy()?
        && !program.getattr("requires_arbiter")?.is_truthy()?
        && program.getattr("trigger_limit")?.is_none())
}

#[pyfunction]
fn original_cast_spell_color_shape(
    effect: &Bound<'_, PyAny>,
    version_field: &str,
) -> PyResult<bool> {
    let version = field(effect, version_field)?;
    Ok(version.is_exact_instance_of::<PyInt>() && version.eq(1)?)
}

#[pyfunction]
fn original_cast_spell_color_item(
    item: &Bound<'_, PyAny>,
    original: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let facts = item.getattr("context")?;
    let phase = field(&facts, "currently_resolving")?;
    let copy = field(&facts, "copied_from_stack")?;
    let copied = copy.is_exact_instance_of::<PyString>() && copy.is_truthy()?;
    let kind = item.getattr("kind")?;
    Ok(
        (kind.eq("triggered_ability")? || kind.eq("triggered_ability_copy")?)
            && phase.is_exact_instance_of::<PyBool>()
            && phase.is_truthy()?
            && !item.getattr("targets")?.is_truthy()?
            && field(&facts, "event")?.eq("spell.cast")?
            && field(&facts, "stack")?.eq(original.getattr("stack_ref")?)?
            && field(&facts, "object_id")?.eq(original.getattr("object_id")?)?
            && field(&facts, "logical_object_id")?.eq(original.getattr("logical_object_id")?)?
            && field(&facts, "card")?.eq(original.getattr("card_ref")?)?
            && field(&facts, "controller")?.eq(original.getattr("controller")?)?
            && (!facts.contains("copied_from_stack")? || copied)
            && (copied
                || item
                    .getattr("controller")?
                    .eq(original.getattr("controller")?)?),
    )
}

#[pyfunction]
fn native_first_multicolored_other_draw_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "whenever a player casts their first multicolored spell each turn, ",
        "each other player draws a card."
    ))
}

#[pyfunction]
fn native_multicolored_cast_ordinal(
    identity: &str,
    expected_colors: Vec<String>,
    casts: Vec<(String, Option<Vec<String>>)>,
) -> Option<usize> {
    let mut occurrences = casts
        .iter()
        .enumerate()
        .filter(|(_, (reference, _))| reference == identity);
    let (index, (_, colors)) = occurrences.next()?;
    let colors = colors.as_ref()?;
    if occurrences.next().is_some() || *colors != expected_colors {
        return None;
    }
    if colors.len() < 2 {
        return Some(0);
    }
    casts[..=index]
        .iter()
        .try_fold(0usize, |count, (_, colors)| {
            Some(count + if colors.as_ref()?.len() >= 2 { 1 } else { 0 })
        })
}

#[pyfunction]
fn native_noncreature_cast_count_damage(body: &str) -> bool {
    body.trim()
        .replace('\u{2019}', "'")
        .eq_ignore_ascii_case(concat!(
            "this creature deals damage to that player equal to the number of ",
            "noncreature spells they've cast this turn."
        ))
}

#[pyfunction]
fn native_excluded_color_cast_loss(text: &str) -> Option<&'static str> {
    let lower = text.trim().to_ascii_lowercase();
    match lower
        .strip_prefix("whenever a player casts a non")?
        .strip_suffix(" spell, that player loses 1 life.")?
    {
        "white" => Some("W"),
        "blue" => Some("U"),
        "black" => Some("B"),
        "red" => Some("R"),
        "green" => Some("G"),
        _ => None,
    }
}

#[pyfunction]
fn native_opponent_spell_action_loss(text: &str) -> bool {
    text.trim().eq_ignore_ascii_case(
        "Whenever an opponent casts or copies an instant or sorcery spell, they lose 1 life.",
    )
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(parse_cast_color_counter_subject, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_noncreature_cast_count_damage,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_excluded_color_cast_loss, module)?)?;
    module.add_function(wrap_pyfunction!(native_opponent_spell_action_loss, module)?)?;
    module.add_function(wrap_pyfunction!(canonical_cast_spell_colors, module)?)?;
    module.add_function(wrap_pyfunction!(original_cast_spell_color_program, module)?)?;
    module.add_function(wrap_pyfunction!(original_cast_spell_color_shape, module)?)?;
    module.add_function(wrap_pyfunction!(original_cast_spell_color_item, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_first_multicolored_other_draw_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_multicolored_cast_ordinal, module)?)?;
    Ok(())
}
