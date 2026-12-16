use crate::python_scalar_bridge::{Value, attr, fields, frozen_map, get, map, sequence, truth};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyModule, PyTuple};

const OWNER: &str = "quorune.rules.temur_sultai_faction";
const PERMISSIONS: &str = "quorune.semantic_runtime.action_permissions";
const KIND: &str = "temur_sultai_faction";
const ANNOTATION: &str = "chosen_temur_sultai_faction";
const ANNOTATION_FIELD: &str = "source_annotation.chosen_temur_sultai_faction";
const LAND_HANDLER: &str = "permission.land.play-own-graveyard-temur-sultai.v1";

fn permission_event(py: Python<'_>) -> PyResult<Value<'_>> {
    attr(py, PERMISSIONS, "ACTION_PERMISSION_EVENT")
}

fn mentions_branch(root: Value<'_>) -> PyResult<bool> {
    let mut pending = vec![root];
    while let Some(value) = pending.pop() {
        if map(&value)? {
            if get(&value, "field")?.eq(ANNOTATION_FIELD)? {
                return Ok(true);
            }
            for child in value.call_method0("values")?.try_iter()? {
                pending.push(child?);
            }
        } else if sequence(&value) {
            for child in value.try_iter()? {
                pending.push(child?);
            }
        }
    }
    Ok(false)
}

fn matches_wire(actual: &Value<'_>, expected: &Value<'_>) -> PyResult<bool> {
    if actual.is_none() {
        return Ok(false);
    }
    frozen_map(actual)?.eq(frozen_map(expected)?)
}

#[pyclass(module = "_quorune_rules_native")]
pub(super) struct TemurSultaiFaction;

#[pymethods]
impl TemurSultaiFaction {
    #[staticmethod]
    fn entry(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        let handler = attr(
            py,
            "quorune.entry_designations",
            "ENTRY_DESIGNATION_HANDLER_ID",
        )?;
        Ok(
            fields!(py, "handler_id" => handler, "schema_version" => 1, "event" => "zone.change",
            "designation" => KIND),
        )
    }

    #[staticmethod]
    fn condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        let conditions = [
            fields!(py, "field" => ANNOTATION_FIELD, "op" => "eq", "value" => "Temur"),
            fields!(py, "field" => "controller", "op" => "eq", "value" => "$source.controller"),
            fields!(py, "field" => "types", "op" => "contains_any", "value" => PyList::new(py, ["instant", "sorcery"])?),
        ];
        Ok(fields!(py, "all" => PyList::new(py, conditions)?))
    }

    #[staticmethod]
    fn mill(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        Ok(fields!(py, "op" => "mill", "player" => "$target.0", "count" => 4))
    }

    #[staticmethod]
    fn target(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        Ok(
            fields!(py, "zones" => PyList::new(py, ["player"])?, "categories" => PyList::new(py, ["player"])?, "count" => 1),
        )
    }

    #[staticmethod]
    fn land(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        let kind = attr(py, PERMISSIONS, "ActionPermissionKind")?
            .getattr("LAND_PLAY_FROM_OWN_GRAVEYARD")?
            .getattr("value")?;
        Ok(
            fields!(py, "handler_id" => LAND_HANDLER, "schema_version" => 1,
            "event" => permission_event(py)?, "permission" => kind),
        )
    }

    #[staticmethod]
    fn runtime_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        let py = program.py();
        let dependencies = program.getattr("capability_dependencies")?;
        let handlers = program.getattr("handlers")?;
        let condition = program.getattr("event_condition")?;
        let mut marked = false;
        for name in ["ENTRY_CAP", "MILL_CAP", "LAND_CAP"] {
            marked |= dependencies.contains(attr(py, OWNER, name)?)?;
        }
        if !marked {
            for handler in handlers.try_iter()? {
                let handler = handler?;
                marked |= get(&handler, "designation")?.eq(KIND)?
                    || get(&handler, "handler_id")?.eq(LAND_HANDLER)?;
            }
        }
        if !marked && !mentions_branch(condition.clone())? {
            return Ok(PyTuple::empty(py).into_any());
        }
        if !program.getattr("cost_schema")?.is_none()
            || !program.getattr("trigger_limit")?.is_none()
        {
            return Err(PyValueError::new_err(
                "Faction choice or branch cannot carry an activation price",
            ));
        }
        let event = program.getattr("event")?;
        let zone = program.getattr("active_zone")?;
        let effects = program.getattr("effects")?;
        let target = program.getattr("target_schema")?;
        let static_shape =
            effects.len()? == 0 && target.is_none() && condition.is_none() && handlers.len()? == 1;
        if static_shape
            && event.eq("zone.change")?
            && zone.eq("all")?
            && matches_wire(&handlers.get_item(0)?, Self::entry(py)?.as_any())?
        {
            return attr(py, OWNER, "ENTRY_DEPS");
        }
        if event.eq("spell.cast")?
            && zone.eq("battlefield")?
            && handlers.len()? == 0
            && matches_wire(&condition, Self::condition(py)?.as_any())?
            && effects.len()? == 1
            && matches_wire(&effects.get_item(0)?, Self::mill(py)?.as_any())?
            && matches_wire(&target, Self::target(py)?.as_any())?
            && truth(&program.getattr("coverage")?.call_method1(
                "__contains__",
                (attr(
                    py,
                    "quorune.ability_fragments",
                    "CURRENT_ABILITY_FRAGMENT_COVERAGE",
                )?,),
            )?)?
        {
            return attr(py, OWNER, "MILL_DEPS");
        }
        if static_shape
            && event.eq(permission_event(py)?)?
            && zone.eq("battlefield")?
            && matches_wire(&handlers.get_item(0)?, Self::land(py)?.as_any())?
        {
            return attr(py, OWNER, "LAND_DEPS");
        }
        Err(PyValueError::new_err(
            "Faction entry and its selected branches require their exact closed descriptors",
        ))
    }

    #[staticmethod]
    fn land_is_live(source: &Value<'_>, descriptor: &Value<'_>) -> PyResult<bool> {
        Ok(matches_wire(descriptor, Self::land(source.py())?.as_any())?
            && get(&source.getattr("annotations")?, ANNOTATION)?.eq("Sultai")?)
    }
}

#[pyfunction]
fn native_paired_faction_entry_kind(text: &str) -> Option<&'static str> {
    match text {
        "as this creature enters, choose believe or doubt." => Some("believe_doubt_faction"),
        "as this enchantment enters, choose khans or dragons." => Some("khans_dragons_faction"),
        "as this enchantment enters, choose mirran or phyrexian." => {
            Some("mirran_phyrexian_faction")
        }
        _ => None,
    }
}

#[pyfunction]
fn native_matches_believe_doubt_pair(lines: Vec<String>) -> bool {
    lines.iter().map(String::as_str).eq([
        "as this creature enters, choose believe or doubt.",
        concat!(
            "• believe — whenever a nontoken creature you control dies, ",
            "create a 2/2 black horror enchantment creature token."
        ),
        concat!(
            "• doubt — at the beginning of your end step, you may return a nonland permanent ",
            "you own to your hand. if you do, draw a card."
        ),
    ])
}

#[pyfunction]
fn native_matches_khans_dragons_pair(lines: Vec<String>) -> bool {
    lines.iter().map(String::as_str).eq([
        "as this enchantment enters, choose khans or dragons.",
        concat!(
            "• khans — at the beginning of your upkeep, exile the top card of your library. ",
            "until end of turn, you may play that card."
        ),
        concat!(
            "• dragons — whenever a creature you control leaves the battlefield, ",
            "this enchantment deals 1 damage to any target."
        ),
    ])
}

pub(super) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_paired_faction_entry_kind, module)?)?;
    module.add_function(wrap_pyfunction!(native_matches_believe_doubt_pair, module)?)?;
    module.add_function(wrap_pyfunction!(native_matches_khans_dragons_pair, module)?)?;
    module.add_class::<TemurSultaiFaction>()
}
