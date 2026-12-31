use crate::owned_graveyard_land_arrivals as rules;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyMapping};

#[pyfunction]
fn first_owned_land_insect_matches(normalized: &str) -> bool {
    normalized
        == concat!(
            "whenever one or more land cards are put into your graveyard from anywhere ",
            "for the first time each turn, create a 1/1 green insect creature token."
        )
}

#[pyfunction]
fn first_owned_land_batch(
    history: &Bound<'_, PyAny>,
    owner: &Bound<'_, PyAny>,
    group: &Bound<'_, PyList>,
) -> PyResult<bool> {
    for event in history.try_iter()? {
        let event = event?;
        if event.getattr("actor")?.eq(owner)? && event.getattr("types")?.contains("land")? {
            let id = event.getattr("object_incarnation")?;
            for row in group.iter() {
                if row.get_item("logical_id")?.eq(&id)? {
                    return Ok(true);
                }
            }
            return Ok(false);
        }
    }
    Ok(false)
}

#[pyfunction]
fn owned_land_graveyard_draw_matches(normalized: &str) -> bool {
    rules::from_anywhere_land_draw(normalized)
}

#[pyfunction]
fn fixed_library_arrival_subject_and_body(text: &str) -> Option<(&'static str, String)> {
    rules::library_arrival_body(text).map(|(kind, body)| (kind, body.to_owned()))
}

#[pyfunction]
fn own_turn_creature_graveyard_arrival_body(text: &str) -> Option<String> {
    rules::own_turn_creature_arrival_body(text).map(str::to_owned)
}

#[pyfunction(signature = (occurrences, fact_factory, required_origin, card_type))]
fn grouped_physical_graveyard_arrivals<'py>(
    occurrences: &Bound<'py, PyAny>,
    fact_factory: &Bound<'py, PyAny>,
    required_origin: Option<&str>,
    card_type: &str,
) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(occurrences.py());
    for entry in occurrences.try_iter()? {
        let entry = entry?;
        let composition = entry.getattr("composition")?;
        let physical =
            composition.is_none() || composition.getattr("physical_arrival")?.is_truthy()?;
        if !physical
            || !entry.getattr("card_object")?.is_truthy()?
            || entry.getattr("token")?.is_truthy()?
        {
            continue;
        }
        let destination = entry.getattr("destination")?;
        if !destination.eq("graveyard")? {
            continue;
        }
        let origin = entry.getattr("origin")?.extract::<String>()?;
        if !rules::is_graveyard_arrival(&origin, "graveyard", required_origin, true, true, false) {
            continue;
        }
        let facts = fact_factory.call1((entry.getattr("current_characteristics")?,))?;
        if !facts.get_item("types")?.contains(card_type)? {
            continue;
        }
        let owner = entry.getattr("owner")?;
        let group = if let Some(rows) = result.get_item(&owner)? {
            rows.cast_into::<PyList>()?
        } else {
            let empty = PyList::empty(occurrences.py());
            result.set_item(&owner, &empty)?;
            empty
        };
        let row = PyDict::new(occurrences.py());
        row.set_item("ref", entry.getattr("card_ref")?)?;
        row.set_item("logical_id", entry.getattr("current_logical_object_id")?)?;
        row.set_item("counter", entry.getattr("zone_change_counter")?)?;
        group.append(row)?;
    }
    Ok(result)
}

#[pyfunction]
fn owned_land_graveyard_draw_program(
    program: &Bound<'_, PyAny>,
    expected_event: &str,
) -> PyResult<bool> {
    let effects = program.getattr("effects")?;
    if !program.getattr("event")?.eq(expected_event)?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("cost_schema")?.is_none()
        || !program.getattr("target_schema")?.is_none()
        || program.getattr("handlers")?.is_truthy()?
        || !program.getattr("trigger_limit")?.is_none()
        || program.getattr("requires_arbiter")?.is_truthy()?
        || effects.len()? != 1
    {
        return Ok(false);
    }
    let effect = effects.get_item(0)?;
    let Ok(mapping) = effect.cast::<PyMapping>() else {
        return Ok(false);
    };
    let count = effect.get_item("count")?;
    let private = effect.get_item("private")?;
    Ok(mapping.len()? == 4
        && effect.get_item("op")?.eq("draw")?
        && effect.get_item("player")?.eq("$controller")?
        && count.is_exact_instance_of::<PyInt>()
        && count.eq(1)?
        && private.is_exact_instance_of::<PyBool>()
        && private.is_truthy()?)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(first_owned_land_insect_matches, module)?)?;
    module.add_function(wrap_pyfunction!(first_owned_land_batch, module)?)?;
    module.add_function(wrap_pyfunction!(owned_land_graveyard_draw_matches, module)?)?;
    module.add_function(wrap_pyfunction!(
        own_turn_creature_graveyard_arrival_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        fixed_library_arrival_subject_and_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        grouped_physical_graveyard_arrivals,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(owned_land_graveyard_draw_program, module)?)?;
    Ok(())
}
