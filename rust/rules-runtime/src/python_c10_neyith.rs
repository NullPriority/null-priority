//! Native C10 grouped-combat and optional hybrid-payment rule bridge.
use crate::python_scalar_bridge::{attr, dict_copy, fields, get, map};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString, PyTuple};

const FIGHT_CAP: &str = "trigger.event.controlled_fight_or_block_group_draw";
const FIGHT_EVENT: &str = "creature.controlled_fight_or_block_group";
const HYBRID_CAP: &str = "combat.resolution.hybrid_double_power_must_be_blocked";
const OP: &str = "double_power_require_block_this_combat";
const MECHANIC: &str = "hybrid-combat-double-power-block-requirement";
const FIGHT_DEPS: [&str; 4] = [
    FIGHT_CAP,
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
];
const HYBRID_DEPS: [&str; 9] = [
    HYBRID_CAP,
    "effect.choice.optional_hybrid_mana_payment",
    "effect.choice.optional_fixed_mana_payment",
    "continuous.resolution.fixed_stat_multiplier",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "combat.block.requirement_this_combat",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
];

fn equal(left: &Bound<'_, PyAny>, right: &Bound<'_, PyAny>) -> PyResult<bool> {
    let frozen = attr(left.py(), "quorune.replacement.immutable", "FrozenMap")?;
    frozen.call1((left,))?.eq(frozen.call1((right,))?)
}

fn value_or_empty<'py>(value: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    if value.is_truthy()? {
        Ok(value)
    } else {
        Ok(PyDict::new(value.py()).into_any())
    }
}

fn compile_node<'py>(
    hybrid: bool,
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
    let matcher = if hybrid {
        "native_hybrid_combat_payment_text"
    } else {
        "native_fight_or_block_draw_text"
    };
    if !attr(py, "_quorune_rules_native", matcher)?
        .call1((normalized,))?
        .is_truthy()?
    {
        return Ok(py.None().into_bound(py));
    }
    let deps = if hybrid {
        PyTuple::new(py, HYBRID_DEPS)?.into_any()
    } else {
        PyTuple::new(py, FIGHT_DEPS)?.into_any()
    };
    let gate = attr(
        py,
        "quorune.compiler.dependency_gate",
        "explicit_capabilities_gate",
    )?
    .call(
        (deps,),
        Some(&fields!(py, "capability_registry" => registry, "capability_profile" => profile)),
    )?;
    let blockers = gate.getattr("blockers")?;
    let reason = if hybrid {
        "Combat payment needs one target, the hybrid price and current-combat block requirement"
    } else {
        "Draw needs the committed fight or newly blocked group"
    };
    let residual_ids = if blockers.is_truthy()? {
        let residual = attr(py, "quorune.compiler.ir_model", "append_residual")?.call(
            (residuals,),
            Some(
                &fields!(py, "kind" => "dependency_contract", "text" => line, "span" => span,
                "reason" => reason, "blockers" => &blockers),
            ),
        )?;
        PyTuple::new(py, [residual])?.into_any()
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
    let (event, condition, effect, target, template, mechanics) = if hybrid {
        (
            "step.begin",
            attr(
                py,
                "quorune.rules.temporary_attack_requirements",
                "created_token_combat_attack_condition",
            )?
            .call0()?,
            C10Neyith::payment(py)?,
            C10Neyith::target_schema(py)?,
            "hybrid-combat-double-block-v1",
            PyTuple::new(
                py,
                [
                    MECHANIC,
                    "fixed-optional-mana-payment",
                    "cr-115-targets",
                    "cr-611-continuous-effects",
                ],
            )?
            .into_any(),
        )
    } else {
        (
            FIGHT_EVENT,
            C10Neyith::fight_condition(py)?,
            C10Neyith::fight_effect(py)?,
            py.None().into_bound(py),
            "controlled-fight-or-block-group-draw-v1",
            PyTuple::new(
                py,
                [
                    "cr-603-handling-triggered-abilities",
                    "cr-121-drawing-a-card",
                ],
            )?
            .into_any(),
        )
    };
    attr(py, "quorune.compiler.ir_model", "OracleNode")?.call((), Some(&fields!(py,
        "node_id" => node_id, "kind" => "triggered_ability", "text" => line, "span" => span,
        "active_zone" => "battlefield", "event" => event, "event_condition" => condition,
        "effects" => PyTuple::new(py, [effect])?, "target_schema" => target,
        "lowerable" => true, "exact" => !blockers.is_truthy()?, "template_id" => template,
        "runtime_coverage" => PyTuple::new(py, ["current_ability_fragment_required"])?,
        "mechanics" => mechanics, "residual_ids" => residual_ids,
        "capability_dependencies" => gate.getattr("capabilities")?, "capability_closure" => reachable,
        "capability_profile" => closure_profile, "capability_fingerprint" => fingerprint)))
}

#[pyclass(frozen)]
pub struct C10Neyith;

#[pymethods]
impl C10Neyith {
    #[staticmethod]
    fn node<'py>(
        hybrid: bool,
        node_id: &Bound<'py, PyAny>,
        line: &Bound<'py, PyAny>,
        material: &Bound<'py, PyAny>,
        span: &Bound<'py, PyAny>,
        registry: &Bound<'py, PyAny>,
        profile: &Bound<'py, PyAny>,
        residuals: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        compile_node(
            hybrid, node_id, line, material, span, registry, profile, residuals,
        )
    }
    #[staticmethod]
    fn fight_condition<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        Ok(
            fields!(py, "field" => "controller", "op" => "eq", "value" => "$source.controller")
                .into_any(),
        )
    }

    #[staticmethod]
    fn fight_effect<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        Ok(
            fields!(py, "op" => "draw", "player" => "$controller", "count" => 1, "private" => true)
                .into_any(),
        )
    }

    #[staticmethod]
    fn fight_runtime<'py>(program: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = program.py();
        if !program
            .getattr("capability_dependencies")?
            .contains(FIGHT_CAP)?
            && !program.getattr("event")?.eq(FIGHT_EVENT)?
        {
            return Ok(PyTuple::empty(py).into_any());
        }
        let effects = program.getattr("effects")?;
        if !program.getattr("event")?.eq(FIGHT_EVENT)?
            || !program.getattr("active_zone")?.eq("battlefield")?
            || !program
                .getattr("ability_id")?
                .call_method1("startswith", ("trigger:",))?
                .is_truthy()?
            || !equal(
                &value_or_empty(program.getattr("event_condition")?)?,
                &Self::fight_condition(py)?,
            )?
            || effects.len()? != 1
            || !equal(&effects.get_item(0)?, &Self::fight_effect(py)?)?
            || !program.getattr("target_schema")?.is_none()
            || !program.getattr("cost_schema")?.is_none()
            || program.getattr("handlers")?.is_truthy()?
            || !program.getattr("trigger_limit")?.is_none()
            || !program
                .getattr("coverage")?
                .contains("current_ability_fragment_required")?
        {
            return Err(PyValueError::new_err(
                "Grouped fighting and becoming blocked require one exact public occurrence",
            ));
        }
        Ok(PyTuple::new(py, FIGHT_DEPS)?.into_any())
    }

    #[staticmethod]
    fn participants<'py>(cards: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = cards.py();
        let rows = PyDict::new(py);
        for card in cards.try_iter()? {
            let card = card?;
            let reference = if card.hasattr("reference")? {
                card.getattr("reference")?
            } else {
                card.getattr("ref")?
            };
            let identity = card.getattr("logical_object_id")?;
            rows.set_item(
                &identity,
                fields!(py, "controller" => card.getattr("controller")?,
                "logical_object_id" => &identity, "reference" => reference),
            )?;
        }
        py.import("builtins")?
            .getattr("tuple")?
            .call1((rows.call_method0("values")?,))
    }

    #[staticmethod]
    fn observed(host: &Bound<'_, PyAny>) -> PyResult<bool> {
        let py = host.py();
        let semantics =
            py.import("builtins")?
                .getattr("getattr")?
                .call1((host, "semantics", py.None()))?;
        if semantics.is_none() {
            return Ok(false);
        }
        for program in semantics
            .call_method1("programs_for_event", (FIGHT_EVENT,))?
            .try_iter()?
        {
            let program = program?;
            if program
                .getattr("capability_dependencies")?
                .contains(FIGHT_CAP)?
                && host
                    .call_method1("semantic_program_is_current_trusted", (&program,))?
                    .is_truthy()?
            {
                return Ok(true);
            }
        }
        Ok(false)
    }

    #[staticmethod]
    fn dispatch<'py>(
        host: &Bound<'py, PyAny>,
        event_id: &Bound<'py, PyAny>,
        origin: &Bound<'py, PyAny>,
        participants: &Bound<'py, PyAny>,
        trigger_batch: &Bound<'py, PyAny>,
        sources: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = host.py();
        let result = PyList::empty(py);
        if !participants.is_truthy()? {
            return Ok(result.into_any());
        }
        if !event_id.get_type().is(&py.get_type::<PyString>())
            || !event_id.is_truthy()?
            || !(origin.eq("fight")? || origin.eq("blocked")?)
        {
            return Err(PyValueError::new_err(
                "A group requires its committed occurrence identity",
            ));
        }
        let rows = py
            .import("builtins")?
            .getattr("tuple")?
            .call1((participants,))?;
        let identities = PyList::empty(py);
        let controllers = pyo3::types::PySet::empty(py)?;
        for row in rows.try_iter()? {
            let row = row?;
            let controller = row.get_item("controller")?;
            controllers.add(&controller)?;
            identities.append(PyTuple::new(
                py,
                [controller, row.get_item("logical_object_id")?],
            )?)?;
        }
        let sorted = py
            .import("builtins")?
            .getattr("sorted")?
            .call1((controllers,))?;
        let qualifies = attr(
            py,
            "_quorune_rules_native",
            "native_fight_or_block_group_qualifies",
        )?;
        for player in sorted.try_iter()? {
            let player = player?;
            if !qualifies
                .call1((&player, &identities))?
                .is(&pyo3::types::PyBool::new(py, true))
            {
                return Err(PyValueError::new_err(
                    "The committed fight or block group has invalid identities",
                ));
            }
            let id = format!("{}:{}:{}", event_id.str()?, origin.str()?, player.str()?);
            let payload = fields!(py, "event_id" => id, "controller" => player,
                "origin" => origin, "members" => &rows);
            let refs = host.call_method(
                "_dispatch_semantic_event",
                (FIGHT_EVENT, payload),
                Some(&fields!(py, "sources" => sources, "trigger_batch" => trigger_batch)),
            )?;
            result.call_method1("extend", (refs,))?;
        }
        Ok(result.into_any())
    }

    #[staticmethod]
    fn target_schema<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        attr(
            py,
            "quorune.compiler.direct_target",
            "direct_permanent_target_spec",
        )?
        .call1(("target creature",))?
        .call_method0("to_target_schema")
    }

    #[staticmethod]
    fn child<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        Ok(fields!(py, "op" => OP, "schema_version" => 1, "card" => "$target.0").into_any())
    }

    #[staticmethod]
    fn validate_bound_child(effect: &Bound<'_, PyAny>) -> PyResult<()> {
        if !attr(
            effect.py(),
            "_quorune_rules_native",
            "native_hybrid_combat_child",
        )?
        .call1((effect,))?
        .is_truthy()?
        {
            let class = attr(
                effect.py(),
                "quorune.semantic_choices.model",
                "SemanticChoiceError",
            )?;
            return Err(PyErr::from_value(
                class.call1(("Combat payment requires its original bound creature",))?,
            ));
        }
        Ok(())
    }

    #[staticmethod]
    fn payment<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let payment = attr(
            py,
            "quorune.compiler.fixed_effect_payment_templates",
            "fixed_effect_payment_spec",
        )?
        .call(
            ("pay {2}{R/G}",),
            Some(&fields!(py, "allow_hybrid_mana" => true)),
        )?;
        if payment.is_none() {
            return Err(PyValueError::new_err(
                "Original hybrid cost cannot be represented",
            ));
        }
        Ok(
            fields!(py, "op" => "offer_optional_mana_payment", "schema_version" => 2,
            "player" => "$controller", "payment" => payment.call_method0("to_dict")?,
            "effects" => PyList::new(py, [Self::child(py)?])?)
            .into_any(),
        )
    }

    #[staticmethod]
    fn child_capabilities<'py>(
        effects: &Bound<'py, PyAny>,
        target: &Bound<'py, PyAny>,
        mechanics: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = effects.py();
        if mechanics.contains(MECHANIC)?
            && effects.len()? == 1
            && equal(&effects.get_item(0)?, &Self::child(py)?)?
            && equal(&value_or_empty(target.clone())?, &Self::target_schema(py)?)?
        {
            return Ok(PyTuple::new(py, HYBRID_DEPS)?.into_any());
        }
        Ok(PyTuple::empty(py).into_any())
    }

    #[staticmethod]
    fn hybrid_runtime<'py>(program: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = program.py();
        let effects = program.getattr("effects")?;
        let mut marked = program
            .getattr("capability_dependencies")?
            .contains(HYBRID_CAP)?;
        if !marked {
            for effect in effects.try_iter()? {
                let effect = effect?;
                let children = effect.call_method1("get", ("effects", PyTuple::empty(py)))?;
                for child in children.try_iter()? {
                    let child = child?;
                    if map(&child)? && get(&child, "op")?.eq(OP)? {
                        marked = true;
                        break;
                    }
                }
                if marked {
                    break;
                }
            }
        }
        if !marked {
            return Ok(PyTuple::empty(py).into_any());
        }
        let condition = attr(
            py,
            "quorune.rules.temporary_attack_requirements",
            "created_token_combat_attack_condition",
        )?
        .call0()?;
        if !program.getattr("event")?.eq("step.begin")?
            || !program.getattr("active_zone")?.eq("battlefield")?
            || !program
                .getattr("ability_id")?
                .call_method1("startswith", ("trigger:",))?
                .is_truthy()?
            || !equal(
                &value_or_empty(program.getattr("event_condition")?)?,
                &condition,
            )?
            || !equal(
                &value_or_empty(program.getattr("target_schema")?)?,
                &Self::target_schema(py)?,
            )?
            || effects.len()? != 1
            || !equal(&effects.get_item(0)?, &Self::payment(py)?)?
            || program.getattr("handlers")?.is_truthy()?
            || !program.getattr("cost_schema")?.is_none()
            || !program.getattr("trigger_limit")?.is_none()
            || !program
                .getattr("coverage")?
                .contains("current_ability_fragment_required")?
        {
            return Err(PyValueError::new_err(
                "Combat payment must retain its original chosen target and fixed hybrid price",
            ));
        }
        Ok(PyTuple::new(py, HYBRID_DEPS)?.into_any())
    }

    #[staticmethod]
    fn apply<'py>(
        host: &Bound<'py, PyAny>,
        effect: &Bound<'py, PyAny>,
        actor: &Bound<'py, PyAny>,
        reason: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = host.py();
        let raw = dict_copy(effect)?;
        for key in ["_runtime_source", "reason"] {
            if raw.contains(key)? {
                raw.del_item(key)?;
            }
        }
        Self::validate_bound_child(raw.as_any())?;
        let target = get(effect, "card")?;
        if target.is_none() {
            return Ok(py.None().into_bound(py));
        }
        let card = host.getattr("_resolve_object")?.call(
            (actor, &target),
            Some(&fields!(py, "zones" => pyo3::types::PySet::new(py, ["battlefield"])?)),
        )?;
        if card.getattr("phased_out")?.is_truthy()?
            || !host
                .call_method1("_effective_type_parts", (&card,))?
                .get_item(0)?
                .contains("creature")?
        {
            return Ok(py.None().into_bound(py));
        }
        let effect_op = attr(
            py,
            "quorune.resolution_characteristic_model",
            "CHARACTERISTIC_OPERATION",
        )?;
        let version = attr(
            py,
            "quorune.rules.fixed_stat_multipliers",
            "STAT_MULTIPLIER_VERSION",
        )?;
        let multiplier = fields!(py, "op" => effect_op, "schema_version" => version, "factor" => 2,
            "stat" => "power", "card" => &target, "_runtime_source" => effect.get_item("_runtime_source")?);
        attr(
            py,
            "quorune.rules.fixed_stat_multipliers",
            "apply_fixed_stat_multiplier",
        )?
        .call(
            (host, multiplier),
            Some(&fields!(py, "actor" => actor, "reason" => reason)),
        )?;
        let identity = attr(
            py,
            "quorune.continuous_effect_model",
            "ContinuousObjectIdentity",
        )?
        .call1((
            card.getattr("object_id")?,
            card.getattr("logical_object_id")?,
        ))?;
        let requirement = attr(
            py,
            "quorune.blocking_requirement_model",
            "ResolvedBlockingRequirement",
        )?
        .call1((
            host.call_method1("_next_ref", ("BR",))?,
            identity,
            py.None(),
        ))?;
        attr(
            py,
            "quorune.combat_relationship_state",
            "commit_blocking_requirement",
        )?
        .call(
            (host.getattr("state")?.getattr("combat")?,),
            Some(&fields!(py, "requirement" => requirement)),
        )?;
        Ok(target)
    }
}
