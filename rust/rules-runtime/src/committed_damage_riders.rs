//! Retain each actual committed permanent incarnation or player once.

use std::collections::HashSet;

type Permanent = (String, String);
type DamageRow = (String, String, Option<String>);
type Recipients = (Vec<Permanent>, Vec<String>);

pub fn committed_allocated_damage_recipients(rows: Vec<DamageRow>) -> Option<Recipients> {
    let mut seen_permanents = HashSet::new();
    let mut seen_players = HashSet::new();
    let mut permanents = Vec::new();
    let mut players = Vec::new();
    for (kind, id, logical) in rows {
        if id.is_empty() {
            return None;
        }
        match (kind.as_str(), logical) {
            ("permanent", Some(logical_id)) if !logical_id.is_empty() => {
                let identity = (id, logical_id);
                if seen_permanents.insert(identity.clone()) {
                    permanents.push(identity);
                }
            }
            ("player", None) => {
                if seen_players.insert(id.clone()) {
                    players.push(id);
                }
            }
            _ => return None,
        }
    }
    Some((permanents, players))
}

#[cfg(feature = "python")]
pub mod python {
    use std::collections::HashMap;

    use pyo3::exceptions::PyValueError;
    use pyo3::prelude::*;
    use pyo3::types::PyInt;

    type CommittedTotal<'py> = (String, String, Bound<'py, PyAny>, bool);
    type CreatureThreshold<'py> = (Bound<'py, PyAny>, Bound<'py, PyAny>, bool);

    fn exact_integer(value: &Bound<'_, PyAny>) -> PyResult<()> {
        if value.is_exact_instance_of::<PyInt>() {
            Ok(())
        } else {
            Err(PyValueError::new_err(
                "Committed damage facts require exact integer amounts",
            ))
        }
    }

    #[pyfunction]
    pub fn committed_permanent_damage_totals<'py>(
        events: &Bound<'py, PyAny>,
    ) -> PyResult<Vec<CommittedTotal<'py>>> {
        let mut indexes = HashMap::<super::Permanent, usize>::new();
        let mut totals: Vec<CommittedTotal<'py>> = Vec::new();
        for event in events.try_iter()? {
            let event = event?;
            if !event.getattr("target_kind")?.eq("permanent")? {
                continue;
            }
            let amount = event.getattr("dealt_amount")?;
            exact_integer(&amount)?;
            if amount.eq(0)? {
                continue;
            }
            if amount.lt(0)? {
                return Err(PyValueError::new_err("Committed damage cannot be negative"));
            }
            let identity = (
                event.getattr("target_object_id")?.extract::<String>()?,
                event
                    .getattr("target_logical_object_id")?
                    .extract::<String>()?,
            );
            let has_deathtouch = event.getattr("source_keywords")?.contains("deathtouch")?;
            let index = *indexes.entry(identity.clone()).or_insert(totals.len());
            if let Some((_, _, total, deathtouch)) = totals.get_mut(index) {
                *total = total.call_method1("__add__", (&amount,))?;
                *deathtouch |= has_deathtouch;
            } else {
                // The result order follows the first committed occurrence, not the hash table.
                totals.push((identity.0, identity.1, amount, has_deathtouch));
            }
        }
        Ok(totals)
    }

    #[pyfunction]
    #[pyo3(signature = (dealt, creature, loyalty, defense, has_deathtouch))]
    pub fn committed_lethal_excess<'py>(
        dealt: &Bound<'py, PyAny>,
        creature: Option<CreatureThreshold<'py>>,
        loyalty: Option<Bound<'py, PyAny>>,
        defense: Option<Bound<'py, PyAny>>,
        has_deathtouch: bool,
    ) -> PyResult<Option<Bound<'py, PyAny>>> {
        exact_integer(dealt)?;
        let zero = 0i32.into_pyobject(dealt.py())?.into_any();
        let mut threshold = if let Some((toughness, marked, marked_deathtouch)) = creature {
            exact_integer(&toughness)?;
            exact_integer(&marked)?;
            let remaining = toughness.call_method1("__sub__", (marked,))?;
            Some(if marked_deathtouch || remaining.le(&zero)? {
                zero.clone()
            } else if has_deathtouch {
                1i32.into_pyobject(dealt.py())?.into_any()
            } else {
                remaining
            })
        } else {
            None
        };
        for amount in [loyalty, defense].into_iter().flatten() {
            exact_integer(&amount)?;
            if match &threshold {
                Some(current) => amount.lt(current)?,
                None => true,
            } {
                threshold = Some(amount);
            }
        }
        threshold
            .map(|threshold| {
                // The state and replay wire keep arbitrary precision Python integers.
                let excess = dealt.call_method1("__sub__", (threshold,))?;
                Ok(if excess.le(&zero)? { zero } else { excess })
            })
            .transpose()
    }

    #[pyfunction]
    pub fn committed_allocated_damage_recipients(
        rows: Vec<super::DamageRow>,
    ) -> Option<super::Recipients> {
        super::committed_allocated_damage_recipients(rows)
    }
}

#[cfg(test)]
mod tests {
    use super::committed_allocated_damage_recipients;

    #[test]
    fn keeps_first_seen_recipients_by_kind_and_incarnation() {
        let permanent = |logical: &str| ("permanent".into(), "p".into(), Some(logical.into()));
        let player = |seat: &str| ("player".into(), seat.into(), None);
        assert_eq!(
            committed_allocated_damage_recipients(vec![
                player("B"),
                permanent("a"),
                player("A"),
                permanent("b"),
                permanent("a"),
                player("B"),
            ]),
            Some((
                vec![("p".into(), "a".into()), ("p".into(), "b".into())],
                vec!["B".into(), "A".into()],
            )),
        );
        assert_eq!(
            committed_allocated_damage_recipients(vec![("permanent".into(), "p".into(), None)]),
            None,
        );
    }
}
