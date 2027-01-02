//! Native descriptor and compiler bridge for committed-target bounty triggers.
use np_python_bridge::python_scalar_bridge::{attr, fields};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyList, PyString, PyTuple};

const CAP: &str = "trigger.targeted_opponent_creature_bounty_counter";
const EVENT: &str = "object.became_target";
const DEPS: [&str; 6] = [
    CAP,
    "trigger.event.normalized_target_announcement",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "resolution.event_object.fixed_result",
    "counter.producer.fixed_effect",
];

#[pyclass(frozen)]
pub struct C10Bounty;

#[pymethods]
impl C10Bounty {
    #[staticmethod]
    fn condition<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let atoms = PyList::new(
            py,
            [
                fields!(py, "field" => "controller", "op" => "ne", "value" => "$source.controller"),
                fields!(py, "field" => "types", "op" => "contains_any", "value" => vec!["creature"]),
                fields!(py, "field" => "stack_controller", "op" => "eq", "value" => "$source.controller"),
                fields!(py, "field" => "stack_kind", "op" => "in", "value" => vec![
                    "spell", "spell_copy", "activated_ability", "activated_ability_copy",
                    "triggered_ability", "triggered_ability_copy",
                ]),
            ],
        )?;
        Ok(fields!(py, "all" => atoms).into_any())
    }

    #[staticmethod]
    fn effect<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        Ok(
            fields!(py, "op" => "place_counters", "card" => "$event.counter_object",
            "counter" => "bounty", "amount" => 1, "source" => "$source")
            .into_any(),
        )
    }

    #[staticmethod]
    fn runtime<'py>(program: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = program.py();
        let deps = program.getattr("capability_dependencies")?;
        let condition = program.getattr("event_condition")?;
        let frozen = attr(py, "quorune.replacement.immutable", "FrozenMap")?;
        let raw = if condition.is_truthy()? {
            condition
        } else {
            fields!(py,).into_any()
        };
        let condition_matches = frozen
            .call1((&raw,))?
            .eq(frozen.call1((Self::condition(py)?,))?)?;
        if !deps.contains(CAP)? && !condition_matches {
            return Ok(PyTuple::empty(py).into_any());
        }
        let effects = program.getattr("effects")?;
        if !program.getattr("event")?.eq(EVENT)?
            || !program.getattr("active_zone")?.eq("battlefield")?
            || !program
                .getattr("ability_id")?
                .call_method1("startswith", ("trigger:",))?
                .is_truthy()?
            || !condition_matches
            || effects.len()? != 1
            || !frozen
                .call1((effects.get_item(0)?,))?
                .eq(frozen.call1((Self::effect(py)?,))?)?
            || !program.getattr("target_schema")?.is_none()
            || !program.getattr("cost_schema")?.is_none()
            || program.getattr("handlers")?.is_truthy()?
            || !program.getattr("trigger_limit")?.is_none()
            || !program
                .getattr("coverage")?
                .contains("current_ability_fragment_required")?
        {
            return Err(PyValueError::new_err(
                "A bounty trigger requires its original sealed occurrence and fixed result",
            ));
        }
        Ok(PyTuple::new(py, DEPS)?.into_any())
    }

    #[staticmethod]
    fn node<'py>(
        node_id: &Bound<'py, PyAny>,
        line: &Bound<'py, PyAny>,
        material: &Bound<'py, PyAny>,
        span: &Bound<'py, PyAny>,
        registry: &Bound<'py, PyAny>,
        profile: &Bound<'py, PyAny>,
        residuals: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = line.py();
        let normalized =
            PyString::new(py, " ").call_method1("join", (material.call_method0("split")?,))?;
        if !attr(
            py,
            "_np_rules_native",
            "native_opponent_target_bounty_text",
        )?
        .call1((normalized,))?
        .is_truthy()?
        {
            return Ok(py.None().into_bound(py));
        }
        let gate = attr(
            py,
            "quorune.compiler.dependency_gate",
            "explicit_capabilities_gate",
        )?
        .call(
            (PyTuple::new(py, DEPS)?,),
            Some(&fields!(py,
                "capability_registry" => registry, "capability_profile" => profile)),
        )?;
        let blockers = gate.getattr("blockers")?;
        let residual_ids = if blockers.is_truthy()? {
            let value = attr(py, "quorune.compiler.ir_model", "append_residual")?.call((residuals,),
                Some(&fields!(py, "kind" => "dependency_contract", "text" => line, "span" => span,
                    "reason" => "Bounty placement requires the original committed target occurrence",
                    "blockers" => &blockers)))?;
            PyTuple::new(py, [value])?.into_any()
        } else {
            PyTuple::empty(py).into_any()
        };
        let closure = gate.getattr("closure")?;
        let (reachable, closure_profile, fingerprint) = if closure.is_none() {
            (
                PyTuple::empty(py).into_any(),
                py.None().into_bound(py),
                py.None().into_bound(py),
            )
        } else {
            (
                closure.getattr("reachable")?,
                closure.getattr("profile")?,
                closure.getattr("fingerprint")?,
            )
        };
        attr(py, "quorune.compiler.ir_model", "OracleNode")?.call((), Some(&fields!(py,
            "node_id" => node_id, "kind" => "triggered_ability", "text" => line, "span" => span,
            "active_zone" => "battlefield", "event" => EVENT, "event_condition" => Self::condition(py)?,
            "effects" => PyTuple::new(py, [Self::effect(py)?])?, "target_schema" => py.None(),
            "lowerable" => true, "exact" => !blockers.is_truthy()?, "template_id" => "bounty-target-announcement-v1",
            "runtime_coverage" => PyTuple::new(py, ["current_ability_fragment_required"])?,
            "mechanics" => PyTuple::new(py, ["cr-603-handling-triggered-abilities", "cr-122-counters"])?,
            "residual_ids" => residual_ids, "capability_dependencies" => gate.getattr("capabilities")?,
            "capability_closure" => reachable, "capability_profile" => closure_profile,
            "capability_fingerprint" => fingerprint)))
    }
}
