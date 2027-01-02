use crate::graveyard_subtype_play as rules;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyString};

#[pyfunction]
fn optional_graveyard_play_subtype(text: &str) -> Option<String> {
    rules::subtype(text)
}

#[pyfunction]
fn graveyard_subtype_play_effect_shape(
    effect: &Bound<'_, PyAny>,
    subtype_field: &str,
    resolved: bool,
) -> PyResult<bool> {
    let read = |key| effect.call_method1("get", (key,));
    let exile = read("exile_on_graveyard")?;
    let card = read("card")?;
    let actor = read("player")?;
    let subtype = read(subtype_field)?;
    Ok(effect.len()? == 6
        && read("op")?.eq("cast_targeted_graveyard_spell")?
        && read("owner_relation")?.eq("you")?
        && exile.is_exact_instance_of::<PyBool>()
        && !exile.is_truthy()?
        && subtype.is_exact_instance_of::<PyString>()
        && subtype.is_truthy()?
        && if resolved {
            actor.is_exact_instance_of::<PyString>()
                && actor.is_truthy()?
                && !actor.extract::<String>()?.starts_with('$')
                && card.is_exact_instance_of::<PyString>()
                && card.is_truthy()?
                && !card.extract::<String>()?.starts_with('$')
        } else {
            actor.eq("$controller")? && card.eq("$target.0")?
        })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(optional_graveyard_play_subtype, module)?)?;
    module.add_function(wrap_pyfunction!(
        graveyard_subtype_play_effect_shape,
        module
    )?)?;
    Ok(())
}
