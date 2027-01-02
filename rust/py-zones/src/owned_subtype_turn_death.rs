use np_python_bridge::python_scalar_bridge::{Value, attr, call, fields, frozen_map, get, truth};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList, PyModule, PyString, PyTuple};

const OWNER: &str = "quorune.rules.owned_subtype_turn_death";
const AMOUNT: &str = "quorune.scalar_effect_amount_model";

#[pyfunction]
fn native_owned_subtype_turn_death_draw(text: &str) -> Option<String> {
    let normalized = text.to_ascii_lowercase();
    let prefix = "whenever a ";
    let suffix = " you control dies during your turn, you draw cards equal to its power.";
    let subtype = normalized.strip_prefix(prefix)?.strip_suffix(suffix)?;
    if subtype.is_empty()
        || !subtype
            .bytes()
            .all(|b| b.is_ascii_alphabetic() || b == b'\'' || b == b'-')
    {
        return None;
    }
    Some(subtype.to_owned())
}

fn condition<'py>(subtype: &Value<'py>) -> PyResult<Value<'py>> {
    let py = subtype.py();
    if !call(
        py,
        "quorune.creature_subtypes",
        "canonical_creature_subtype",
        (subtype,),
        None,
    )?
    .eq(subtype)?
    {
        return Err(PyValueError::new_err(
            "The dying creature needs its canonical printed subtype",
        ));
    }
    let clauses = [
        fields!(py, "field" => "subtypes", "op" => "contains_any", "value" => PyList::new(py, [subtype])?),
        fields!(py, "field" => "previous_controller", "op" => "eq", "value" => "$source.controller"),
        fields!(py, "field" => "source_controller_is_active_player", "op" => "eq", "value" => true),
    ];
    Ok(fields!(py, "all" => PyList::new(py, clauses)?).into_any())
}

fn event_object(py: Python<'_>) -> PyResult<Value<'_>> {
    attr(py, AMOUNT, "ScalarAmountOrigin")?.getattr("EVENT_OBJECT")
}

fn draw_effect(py: Python<'_>) -> PyResult<Value<'_>> {
    let amount = call(
        py,
        AMOUNT,
        "ScalarEffectAmountSpec",
        (event_object(py)?,),
        Some(&fields!(py, "characteristic" => "power")),
    )?;
    Ok(fields!(py, "op" => "draw", "player" => "$controller",
        "count" => amount.call_method0("to_dict")?, "private" => true)
    .into_any())
}

fn closed_program(program: &Value<'_>) -> PyResult<bool> {
    let py = program.py();
    let raw_condition = program.getattr("event_condition")?;
    let clauses = raw_condition.get_item("all")?;
    let subtypes = clauses.get_item(0)?.get_item("value")?;
    let effects = program.getattr("effects")?;
    Ok(clauses.len()? == 3
        && subtypes.len()? == 1
        && frozen_map(&raw_condition)?.eq(frozen_map(&condition(&subtypes.get_item(0)?)?)?)?
        && program.getattr("event")?.eq("creature.dies")?
        && program.getattr("active_zone")?.eq("battlefield")?
        && truth(
            &program
                .getattr("ability_id")?
                .call_method1("startswith", ("trigger:",))?,
        )?
        && program.getattr("target_schema")?.is_none()
        && program.getattr("cost_schema")?.is_none()
        && !truth(&program.getattr("handlers")?)?
        && program.getattr("coverage")?.contains(attr(
            py,
            "quorune.ability_fragments",
            "CURRENT_ABILITY_FRAGMENT_COVERAGE",
        )?)?
        && effects.len()? == 1
        && frozen_map(&effects.get_item(0)?)?.eq(frozen_map(&draw_effect(py)?)?)?)
}

#[pyclass(module = "_np_rules_native")]
pub(super) struct OwnedSubtypeTurnDeath;

#[pymethods]
impl OwnedSubtypeTurnDeath {
    #[staticmethod]
    fn death_condition<'py>(subtype: &Value<'py>) -> PyResult<Value<'py>> {
        condition(subtype)
    }

    #[staticmethod]
    fn death_draw_effect(py: Python<'_>) -> PyResult<Value<'_>> {
        draw_effect(py)
    }

    #[staticmethod]
    fn runtime_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        let py = program.py();
        let cap = attr(py, OWNER, "CAPABILITY")?;
        let declared = call(
            py,
            "builtins",
            "getattr",
            (program, "capability_dependencies", PyTuple::empty(py)),
            None,
        )?;
        if !declared.contains(&cap)? {
            return Ok(PyTuple::empty(py).into_any());
        }
        let invalid = || {
            PyValueError::new_err(
                "Controlled subtype death draw requires its original turn, subtype and event power",
            )
        };
        if !closed_program(program).map_err(|_| invalid())? {
            return Err(invalid());
        }
        Ok(PyTuple::new(
            py,
            [
                cap,
                PyString::new(py, "trigger.event.normalized_zone_change").into_any(),
                PyString::new(py, "trigger.placement.apnap").into_any(),
                PyString::new(py, "zone.draw.library_to_hand").into_any(),
                attr(py, AMOUNT, "SCALAR_AMOUNT_CAPABILITY")?,
            ],
        )?
        .into_any())
    }

    #[staticmethod]
    fn capture_death_power_context<'py>(
        host: &Value<'py>,
        program: &Value<'py>,
        event: &str,
        context: &Value<'py>,
    ) -> PyResult<Bound<'py, PyDict>> {
        let py = host.py();
        if !truth(&Self::runtime_dependencies(program)?)? {
            return Ok(PyDict::new(py));
        }
        let reference = get(context, "card")?;
        let identity = get(context, "card_object_identity")?;
        let power = get(context, "power")?;
        if event != "creature.dies"
            || !get(context, "from")?.eq("battlefield")?
            || !get(context, "to")?.eq("graveyard")?
            || !reference.is_exact_instance_of::<PyString>()
            || !identity.is_exact_instance_of::<PyString>()
            || !power.is_exact_instance_of::<PyInt>()
        {
            return Err(PyValueError::new_err(
                "Subtype death draw lost its original signed power and incarnation",
            ));
        }
        for card in host
            .getattr("state")?
            .getattr("cards")?
            .call_method0("values")?
            .try_iter()?
        {
            let card = card?;
            if !card.getattr("ref")?.eq(&reference)? {
                continue;
            }
            let id = card.getattr("object_id")?;
            let prefix = format!("{}@", id.extract::<String>()?);
            if truth(&identity.call_method1("startswith", (&prefix,))?)?
                && truth(
                    &identity
                        .call_method1("removeprefix", (&prefix,))?
                        .call_method0("isdigit")?,
                )?
            {
                let snapshot = fields!(py, "ref" => reference, "object_id" => id,
                    "logical_object_id" => identity, "zone" => "battlefield", "power" => power,
                    "toughness" => get(context, "toughness")?, "mana_value" => get(context, "mana_value")?);
                let facts = PyDict::new(py);
                facts.set_item(event_object(py)?.getattr("value")?, snapshot)?;
                let result = PyDict::new(py);
                result.set_item(attr(py, AMOUNT, "SCALAR_REFERENCE_CONTEXT")?, facts)?;
                return Ok(result);
            }
            break;
        }
        Err(PyValueError::new_err(
            "Subtype death draw lost its original public event object",
        ))
    }
}

#[pyfunction]
fn is_other_controlled_rat_toxic_one_text(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case("Other Rats you control have toxic 1.")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        is_other_controlled_rat_toxic_one_text,
        module
    )?)?;
    module.add_class::<OwnedSubtypeTurnDeath>()?;
    module.add_function(wrap_pyfunction!(
        native_owned_subtype_turn_death_draw,
        module
    )?)?;
    Ok(())
}
