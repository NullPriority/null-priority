//! Fixed source damage to one opponent or their creature or planeswalker.
use np_python_bridge::python_scalar_bridge::{Value, attr, fields, string, tuple};
use pyo3::prelude::*;

fn schema(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(fields!(py,"zones"=>vec!["player","battlefield"],"categories"=>vec!["player","permanent"],
        "count"=>1,"predicate"=>"player_or_creature_or_planeswalker","controller_relation"=>"opponent").into_any())
}
fn compiled<'py>(
    text: &Value<'py>,
    name: &Value<'py>,
    source_is_permanent: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = text.py();
    if !source_is_permanent.is(&pyo3::types::PyBool::new(py, true)) {
        return Ok(py.None().into_bound(py));
    }
    let normalized = string(py, " ").call_method1("join", (text.call_method0("split")?,))?;
    let re = py.import("quorune.compiler.regex_working_set")?;
    let found=re.call_method1("fullmatch",(concat!(r"(?P<source>.+?) deals (?P<amount>[1-9][0-9]*) damage to ",
        r"target opponent, creature an opponent controls, or planeswalker an opponent controls[.]?"),&normalized,re.getattr("I")?))?;
    if found.is_none() {
        return Ok(py.None().into_bound(py));
    }
    let subject = found.get_item("source")?;
    let lowercase = subject.call_method0("casefold")?;
    let mut self_reference = false;
    for candidate in [
        "this permanent",
        "this planeswalker",
        "this creature",
        "this artifact",
        "this enchantment",
    ] {
        if lowercase.eq(candidate)? {
            self_reference = true;
            break;
        }
    }
    let named = if name.is_none() {
        false
    } else {
        let spec =
            attr(py, "quorune.rules.source_references", "SourceReferenceSpec")?.call1((name,))?;
        spec.call_method1("matches", (&subject,))?.is_truthy()?
    };
    if !self_reference && !named {
        return Ok(py.None().into_bound(py));
    }
    let amount = py
        .import("builtins")?
        .getattr("int")?
        .call1((found.get_item("amount")?,))?;
    let effect =
        fields!(py,"op"=>"damage","source"=>"$source","target"=>"$target.0","amount"=>amount);
    tuple(
        py,
        &[
            string(
                py,
                "damage-fixed-opponent-or-opposing-creature-or-planeswalker-v1",
            ),
            tuple(py, &[effect.into_any()])?,
            schema(py)?,
            tuple(
                py,
                &[string(py, "cr-120-damage"), string(py, "cr-115-targets")],
            )?,
        ],
    )
}
#[pyclass(frozen)]
pub struct OpponentDamageTarget;
#[pymethods]
impl OpponentDamageTarget {
    #[staticmethod]
    fn schema<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        schema(py)
    }
    #[staticmethod]
    fn compile<'py>(
        text: &Bound<'py, PyAny>,
        name: &Bound<'py, PyAny>,
        source_is_permanent: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        compiled(text, name, source_is_permanent)
    }
}
