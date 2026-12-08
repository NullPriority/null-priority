//! Controller-distinct target grammar over the existing announced-set owner.

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySlice, PyString, PyTuple};

type TargetResult<'py> = PyResult<Option<Bound<'py, PyTuple>>>;

const PER_PLAYER: &str = "fixed-per-player-target-set";

fn normalized(py: Python<'_>, text: &str) -> PyResult<String> {
    let folded = PyString::new(py, &text.replace('’', "'")).call_method0("casefold")?;
    let terms: Vec<String> = folded.call_method0("split")?.extract()?;
    Ok(terms.join(" "))
}

fn paired_controller_return<'py>(py: Python<'py>, text: &str) -> TargetResult<'py> {
    if normalized(py, text)?
        != "choose two target creatures controlled by different players. return those creatures to their owners' hands."
    {
        return Ok(None);
    }
    let original = py
        .import("quorune.compiler.fixed_homogeneous_target_sets")?
        .call_method1(
            "fixed_homogeneous_target_set_effect_template",
            ("Return two target creatures to their owners' hands.",),
        )?
        .call_method0("compiled")?;
    let name: String = original.get_item(0)?.extract()?;
    let schema = py
        .import("builtins")?
        .getattr("dict")?
        .call1((original.get_item(2)?,))?;
    schema.set_item("distinct_controllers", true)?;
    Ok(Some(PyTuple::new(
        py,
        [
            PyString::new(py, &format!("{name}-distinct-controllers")).into_any(),
            original.get_item(1)?,
            schema,
            original.get_item(3)?,
        ],
    )?))
}

fn announced_per_player_targets<'py>(py: Python<'py>, text: &str) -> TargetResult<'py> {
    let regex = py.import("quorune.compiler.regex_working_set")?;
    let ignore = regex.getattr("I")?;
    // This phrase announces a subset of opposing controllers, then exactly
    // one controlled object per chosen controller. The incumbent optional
    // one-per-controller schema produces that same complete set of actions.
    let normalized_text = normalized(py, text)?;
    let standard =
        "For each opponent, destroy up to one target nonland permanent that player controls.";
    let trimmed = if matches!(
        normalized_text.as_str(),
        "for any number of opponents, destroy target nonland permanent that player controls."
            | "for any number of opponents, destroy target nonland permanent that opponent controls."
    ) {
        PyString::new(py, standard).into_any()
    } else {
        PyString::new(py, text).call_method0("strip")?
    };
    let clause = regex.call_method1(
        "fullmatch",
        (
            r"For each (?P<players>opponent|player), (?P<body>.+)",
            trimmed,
            &ignore,
        ),
    )?;
    if clause.is_none() {
        return Ok(None);
    }
    let body = clause.get_item("body")?;
    let qualifiers = regex
        .call_method1(
            "finditer",
            (
                r"\bthat (?P<who>player|opponent) controls\b",
                &body,
                &ignore,
            ),
        )?
        .try_iter()?
        .collect::<PyResult<Vec<_>>>()?;
    if qualifiers.len() != 1
        || regex
            .call_method1("findall", (r"\bup to one target\b", &body, &ignore))?
            .len()?
            != 1
    {
        return Ok(None);
    }
    let qualifier = &qualifiers[0];
    let all_players = clause
        .get_item("players")?
        .call_method0("casefold")?
        .eq("player")?;
    if all_players
        && qualifier
            .get_item("who")?
            .call_method0("casefold")?
            .eq("opponent")?
    {
        return Ok(None);
    }
    let relation = if all_players { "any" } else { "opponent" };
    let replacement = if all_players {
        ""
    } else {
        "an opponent controls"
    };
    let start = qualifier.call_method0("start")?.extract()?;
    let end = qualifier.call_method0("end")?.extract()?;
    let prefix: String = body.get_item(PySlice::new(py, 0, start, 1))?.extract()?;
    let suffix: String = body
        .get_item(PySlice::new(py, end, isize::MAX, 1))?
        .extract()?;
    let subject = format!("{prefix}{replacement}{suffix}");
    let prototype = regex.call_method1(
        "sub",
        (
            r"\bup to one target\b",
            "any number of target",
            subject,
            0,
            ignore,
        ),
    )?;
    let compiled = py
        .import("quorune.compiler.any_number_target_sets")?
        .call_method1("any_number_target_set_template", (prototype,))?;
    if compiled.is_none() {
        return Ok(None);
    }
    let schema = compiled.get_item(2)?;
    if !schema
        .call_method1("get", ("zones",))?
        .eq(PyList::new(py, ["battlefield"])?)?
        || !schema
            .call_method1("get", ("categories",))?
            .eq(PyList::new(py, ["permanent"])?)?
        || !schema
            .call_method1("get", ("controller_relation", "any"))?
            .eq(relation)?
    {
        return Ok(None);
    }
    let deepcopy = py.import("copy")?.getattr("deepcopy")?;
    let dict = py.import("builtins")?.getattr("dict")?;
    let schema = deepcopy.call1((dict.call1((schema,))?,))?;
    schema.set_item("distinct_controllers", true)?;
    schema.set_item("retain_controller", true)?;
    let mut mechanics = compiled
        .get_item(3)?
        .try_iter()?
        .collect::<PyResult<Vec<_>>>()?;
    mechanics.push(PyString::new(py, PER_PLAYER).into_any());
    let mechanics = dict.call_method1("fromkeys", (PyTuple::new(py, mechanics)?,))?;
    let mechanics = py
        .import("builtins")?
        .getattr("tuple")?
        .call1((mechanics,))?;
    let name: String = compiled.get_item(0)?.extract()?;
    Ok(Some(PyTuple::new(
        py,
        [
            PyString::new(py, &format!("{name}-per-player")).into_any(),
            compiled.get_item(1)?,
            schema,
            mechanics,
        ],
    )?))
}

#[pyclass]
pub(crate) struct PerPlayerTargetCompiler;

#[pymethods]
impl PerPlayerTargetCompiler {
    #[staticmethod]
    fn paired_controller_return_template<'py>(py: Python<'py>, text: &str) -> TargetResult<'py> {
        paired_controller_return(py, text)
    }

    #[staticmethod]
    fn per_player_target_set_template<'py>(py: Python<'py>, text: &str) -> TargetResult<'py> {
        if let Some(result) = paired_controller_return(py, text)? {
            return Ok(Some(result));
        }
        let scope = PyDict::new(py);
        scope.set_item("per_opponent", true)?;
        let control = py
            .import("quorune.compiler.fixed_control_templates")?
            .getattr("targeted_control_set_template")?
            .call((text,), Some(&scope))?;
        if !control.is_none() {
            return Ok(Some(control.cast_into::<PyTuple>()?));
        }
        announced_per_player_targets(py, text)
    }

    #[staticmethod]
    fn controlled_destruction_source_counter_template<'py>(
        py: Python<'py>,
        text: &str,
    ) -> TargetResult<'py> {
        let folded: String = PyString::new(py, text)
            .call_method0("strip")?
            .call_method0("casefold")?
            .extract()?;
        if folded
            != concat!(
                "for each player, destroy up to one target creature that player controls. ",
                "if a creature you controlled was destroyed this way, put two +1/+1 counters on this vehicle."
            )
        {
            return Ok(None);
        }
        let owner = py.import("quorune.rules.controlled_destruction_source_counters")?;
        let effect = owner.call_method0("controlled_destruction_source_counter_effect")?;
        let targets = owner.call_method0("creature_target_role_schema")?;
        let mechanics = PyTuple::new(
            py,
            [
                PyString::new(py, PER_PLAYER).into_any(),
                owner.getattr("SOURCE_COUNTER_REWARD_MECHANIC")?,
                PyString::new(py, "cr-115-targets").into_any(),
            ],
        )?;
        Ok(Some(PyTuple::new(
            py,
            [
                owner.getattr("SOURCE_COUNTER_REWARD_TEMPLATE")?,
                PyTuple::new(py, [effect])?.into_any(),
                targets,
                mechanics.into_any(),
            ],
        )?))
    }
}
