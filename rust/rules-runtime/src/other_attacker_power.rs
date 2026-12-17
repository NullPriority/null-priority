#[cfg(feature = "python")]
use pyo3::exceptions::PyValueError;
#[cfg(feature = "python")]
use pyo3::prelude::*;
#[cfg(feature = "python")]
use pyo3::types::{PyDict, PyModule};

#[cfg_attr(feature = "python", pyfunction)]
fn native_other_attacker_power_body(body: &str) -> bool {
    body.split_whitespace().collect::<Vec<_>>().join(" ")
        .replace('’', "'").eq_ignore_ascii_case(
            "you may have other attacking creatures get +X/+X until end of turn, where X is this creature's power."
        )
}

// Called once after the authenticated resolution choice. Return fixed identities
// and a fixed magnitude, never a continuous attacker predicate.
#[cfg(feature = "python")]
#[cfg_attr(feature = "python", pyfunction)]
fn native_other_attacker_power_snapshot(
    host: &Bound<'_, PyAny>,
    item: &Bound<'_, PyAny>,
    accepted: bool,
) -> PyResult<(i64, Vec<(String, String)>)> {
    let py = host.py();
    let context = item.getattr("context")?;
    let identity = context
        .get_item("source_logical_object_id")?
        .extract::<String>()?;
    if identity.is_empty()
        || !item.getattr("kind")?.eq("triggered_ability")?
        || !context.get_item("event")?.eq("creature.attacks")?
        || !context.get_item("currently_resolving")?.extract::<bool>()?
        || item.getattr("targets")?.is_truthy()?
    {
        return Err(PyValueError::new_err(
            "Expected resolving untargeted attack trigger",
        ));
    }
    if !accepted {
        return Ok((0, Vec::new()));
    }
    let amount = py
        .import("quorune.rules.source_power_firebending")?
        .getattr("AMOUNT")?
        .call_method0("to_dict")?;
    let kwargs = PyDict::new(py);
    kwargs.set_item("use_phased_source_lki", true)?;
    let power = py
        .import("quorune.scalar_effect_amounts")?
        .getattr("resolve_scalar_effect_amount")?
        .call((host, amount, item), Some(&kwargs))?
        .extract::<i64>()?
        .max(0);
    let mut recipients = Vec::new();
    if power > 0 {
        let others = py
            .import("quorune.rules.other_attacker_token_modes")?
            .getattr("_other_attacking_creatures")?
            .call1((host, identity))?;
        for card in others.try_iter()? {
            let card = card?;
            recipients.push((
                card.getattr("object_id")?.extract()?,
                card.getattr("logical_object_id")?.extract()?,
            ));
        }
    }
    Ok((power, recipients))
}

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_other_attacker_power_body, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_other_attacker_power_snapshot,
        module
    )?)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn optional_other_attackers_only() {
        let body = "You may have other attacking creatures get +X/+X until end of turn, where X is this creature’s power.";
        assert!(native_other_attacker_power_body(body));
        for (old, new) in [
            ("other ", ""),
            ("attacking ", ""),
            ("You may have ", ""),
            ("power", "toughness"),
            ("end of turn", "end of combat"),
        ] {
            assert!(!native_other_attacker_power_body(&body.replace(old, new)));
        }
    }
}
