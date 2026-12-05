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
    use pyo3::prelude::*;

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
