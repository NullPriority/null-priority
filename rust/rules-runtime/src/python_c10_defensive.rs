//! Native bridge for current opponent defensive-ability removal.
use crate::python_scalar_bridge::{attr, dict_copy, fields, get, map};
use pyo3::exceptions::{PyKeyError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyList, PyTuple};

const CAP: &str = "continuous.resolution.opponent_defensive_ability_removal";
const MECHANIC: &str = "opponent-defensive-ability-removal";
const KEYWORDS: [&str; 5] = ["Hexproof", "Indestructible", "Protection", "Shroud", "Ward"];
const DEPS: [&str; 6] = [
    CAP,
    "continuous.resolution.opponent_permanent_keyword_removal",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "protection.typed.debt",
    "trigger.keyword.ward.fixed_generic",
    "target.protection.hexproof_qualified",
];

fn same(a: &Bound<'_, PyAny>, b: &Bound<'_, PyAny>) -> PyResult<bool> {
    let frozen = attr(a.py(), "quorune.replacement.immutable", "FrozenMap")?;
    frozen.call1((a,))?.eq(frozen.call1((b,))?)
}

#[pyclass(frozen)]
pub struct C10Defensive;

#[pymethods]
impl C10Defensive {
    #[staticmethod]
    fn effect<'py>(actor: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = actor.py();
        let query = attr(
            py,
            "quorune.rules.temporary_keyword_removal",
            "opponent_permanent_keyword_removal_query",
        )?
        .call((), Some(&fields!(py, "actor" => actor)))?
        .call_method0("to_dict")?;
        Ok(
            fields!(py, "op" => attr(py, "quorune.rules.temporary_keyword_removal", "OPERATION")?,
            "schema_version" => 11, "predicate" => query, "power" => 0, "toughness" => 0,
            "remove_keywords" => PyList::new(py, KEYWORDS)?, "keywords" => PyList::empty(py))
            .into_any(),
        )
    }

    #[staticmethod]
    fn uses(value: &Bound<'_, PyAny>) -> PyResult<bool> {
        let py = value.py();
        let names = get(value, "remove_keywords")?;
        if !(names.is_instance_of::<PyTuple>() || names.is_instance_of::<PyList>()) {
            return Ok(false);
        }
        let sequence = py.import("builtins")?.getattr("tuple")?.call1((names,))?;
        Ok(get(value, "op")?.eq(attr(
            py,
            "quorune.rules.temporary_keyword_removal",
            "OPERATION",
        )?)? && sequence.eq(PyTuple::new(py, KEYWORDS)?)?)
    }

    #[staticmethod]
    fn matches(value: &Bound<'_, PyAny>, actor: &Bound<'_, PyAny>) -> PyResult<bool> {
        let py = value.py();
        for key in ["schema_version", "power", "toughness"] {
            if !get(value, key)?.get_type().is(&py.get_type::<PyInt>()) {
                return Ok(false);
            }
        }
        same(value, &Self::effect(actor)?)
    }

    #[staticmethod]
    fn valid_cost(cost: &Bound<'_, PyAny>) -> PyResult<bool> {
        let py = cost.py();
        if !map(cost)?
            || !attr(py, "_quorune_rules_native", "native_nonzero_mana_profile")?
                .call1((get(cost, "mana")?, (("GENERIC", 1),)))?
                .is_truthy()?
            || !get(cost, "tap_source")?.is(&PyBool::new(py, false))
        {
            return Ok(false);
        }
        let thawed = attr(py, "quorune.replacement.immutable", "thaw_value")?.call1((cost,))?;
        let normalized = dict_copy(&thawed)?;
        normalized.set_item("text", "{T}")?;
        normalized.set_item("tap_source", true)?;
        normalized.set_item(
            "mana",
            fields!(py, "B" => 0, "C" => 0, "G" => 0, "GENERIC" => 0,
            "R" => 0, "U" => 0, "W" => 0),
        )?;
        attr(
            py,
            "quorune.compiler.activated_costs",
            "plain_tap_activation_price_is_closed",
        )?
        .call1((normalized,))?
        .is_truthy()
    }

    #[staticmethod]
    fn template<'py>(ability: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = ability.py();
        let text = ability.getattr("effect_text")?;
        let normalized = pyo3::types::PyString::new(py, " ")
            .call_method1("join", (text.call_method0("split")?,))?;
        let cost = attr(
            py,
            "quorune.compiler.activated_costs",
            "activated_ability_cost",
        )?;
        if !attr(
            py,
            "_quorune_rules_native",
            "native_remove_defensive_opponents_text",
        )?
        .call1((normalized,))?
        .is_truthy()?
            || !ability.getattr("compiled_cost")?.is_truthy()?
            || !Self::valid_cost(&cost.call1((ability,))?)?
            || !ability
                .getattr("zones")?
                .eq(PyTuple::new(py, ["battlefield"])?)?
            || ability.getattr("mana_ability")?.is_truthy()?
            || ability.getattr("sorcery_speed")?.is_truthy()?
        {
            return Ok(py.None().into_bound(py));
        }
        Ok(PyTuple::new(
            py,
            [
                pyo3::types::PyString::new(py, "opponent-defensive-ability-removal-v1").into_any(),
                PyTuple::new(
                    py,
                    [Self::effect(
                        &pyo3::types::PyString::new(py, "$controller").into_any(),
                    )?],
                )?
                .into_any(),
                py.None().into_bound(py),
                PyTuple::new(py, [MECHANIC, "cr-611-continuous-effects"])?.into_any(),
            ],
        )?
        .into_any())
    }

    #[staticmethod]
    fn node_capabilities<'py>(
        effects: &Bound<'py, PyAny>,
        target: &Bound<'py, PyAny>,
        zone: &Bound<'py, PyAny>,
        cost: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = effects.py();
        if target.is_none()
            && zone.eq("battlefield")?
            && effects.len()? == 1
            && same(
                &effects.get_item(0)?,
                &Self::effect(&pyo3::types::PyString::new(py, "$controller").into_any())?,
            )?
            && Self::valid_cost(cost)?
        {
            return Ok(PyTuple::new(py, DEPS)?.into_any());
        }
        Ok(PyTuple::empty(py).into_any())
    }

    #[staticmethod]
    fn runtime<'py>(program: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = program.py();
        let effects = program.getattr("effects")?;
        let mut marked = program.getattr("capability_dependencies")?.contains(CAP)?;
        if !marked {
            for effect in effects.try_iter()? {
                if Self::uses(&effect?)? {
                    marked = true;
                    break;
                }
            }
        }
        if !marked {
            return Ok(PyTuple::empty(py).into_any());
        }
        let handlers = program.getattr("handlers")?;
        if !program.getattr("event")?.eq("activate")?
            || !program.getattr("active_zone")?.eq("battlefield")?
            || handlers.len()? != 1
            || !program.getattr("event_condition")?.is_none()
            || !program.getattr("trigger_limit")?.is_none()
            || program
                .getattr("provenance")?
                .call_method1("get", ("granted_only",))?
                .is_truthy()?
        {
            return Err(PyValueError::new_err(
                "Defensive removal needs its original fixed-price activation",
            ));
        }
        let ability = attr(
            py,
            "quorune.semantic_runtime.activated_abilities",
            "ActivatedAbilityCatalogHandler",
        )?
        .call0()?
        .call_method1("validate", (handlers.get_item(0)?,))?;
        let cost = attr(
            py,
            "quorune.compiler.activated_costs",
            "activated_ability_cost",
        )?
        .call1((&ability,))?;
        let required = Self::node_capabilities(
            &effects,
            &program.getattr("target_schema")?,
            &program.getattr("active_zone")?,
            &program.getattr("cost_schema")?,
        )?;
        let expected_id = format!("ability:{}", ability.getattr("ability_id")?.str()?);
        if !required.is_truthy()?
            || Self::template(&ability)?.is_none()
            || !ability
                .getattr("builtin_semantic_key")?
                .eq(program.getattr("key")?)?
            || !program.getattr("ability_id")?.eq(expected_id)?
            || !same(&cost, &program.getattr("cost_schema")?)?
        {
            return Err(PyValueError::new_err(
                "Defensive removal lost its exact activation or current opponent set",
            ));
        }
        Ok(required)
    }

    #[staticmethod]
    fn apply_layer(state: &Bound<'_, PyAny>) -> PyResult<()> {
        let py = state.py();
        let list = py.import("builtins")?.getattr("list")?;
        let labels = list.call1((state.getattr("abilities")?,))?;
        let fragments = list.call1((state.getattr("ability_fragments")?,))?;
        let types = PyTuple::new(
            py,
            [
                attr(py, "quorune.ability_fragments", "ProtectionSpec")?,
                attr(py, "quorune.trigger_participation", "WardSpec")?,
            ],
        )?;
        let flags = PyList::empty(py);
        for fragment in fragments.try_iter()? {
            flags.append(fragment?.is_instance(types.as_any())?)?;
        }
        let indices = attr(
            py,
            "_quorune_rules_native",
            "native_defensive_keyword_survivors",
        )?
        .call1((&labels, flags))?;
        let kept_labels = PyList::empty(py);
        for index in indices.get_item(0)?.try_iter()? {
            kept_labels.append(labels.get_item(index?)?)?;
        }
        let kept_fragments = PyList::empty(py);
        for index in indices.get_item(1)?.try_iter()? {
            kept_fragments.append(fragments.get_item(index?)?)?;
        }
        state.setattr("abilities", kept_labels)?;
        state.setattr("ability_fragments", kept_fragments)
    }

    #[staticmethod]
    fn removes_any(labels: &Bound<'_, PyAny>) -> PyResult<bool> {
        let py = labels.py();
        let sorted = py.import("builtins")?.getattr("sorted")?.call1((labels,))?;
        let result = attr(
            py,
            "_quorune_rules_native",
            "native_defensive_keyword_survivors",
        )?
        .call1((sorted, PyList::empty(py)))?;
        Ok(result.get_item(0)?.len()? != labels.len()?)
    }

    #[staticmethod]
    fn closed(program: &Bound<'_, PyAny>) -> PyResult<bool> {
        let py = program.py();
        let required = match Self::runtime(program) {
            Ok(value) => value,
            Err(error)
                if error.is_instance_of::<PyTypeError>(py)
                    || error.is_instance_of::<PyValueError>(py)
                    || error.is_instance_of::<PyKeyError>(py) =>
            {
                return Ok(false);
            }
            Err(error) => return Err(error),
        };
        if !required.is_truthy()? {
            return Ok(false);
        }
        let dependencies = program.getattr("capability_dependencies")?;
        for item in required.try_iter()? {
            if !dependencies.contains(item?)? {
                return Ok(false);
            }
        }
        Ok(true)
    }
}
