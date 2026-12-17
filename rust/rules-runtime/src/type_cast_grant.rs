//! One allowance per nonland spell type, scoped to one resolving effect.
//! Supply the prospective spell's types after face selection.

#[cfg(feature = "python")]
mod python {
    use super::{Candidate, Grant, SpellType};
    use pyo3::prelude::*;

    const TYPES: [SpellType; 8] = [
        SpellType::Artifact,
        SpellType::Battle,
        SpellType::Creature,
        SpellType::Enchantment,
        SpellType::Instant,
        SpellType::Kindred,
        SpellType::Planeswalker,
        SpellType::Sorcery,
    ];

    fn name(kind: SpellType) -> String {
        format!("{kind:?}")
    }

    fn parse(value: &str) -> Option<SpellType> {
        TYPES
            .into_iter()
            .find(|kind| name(*kind).eq_ignore_ascii_case(value))
    }

    #[pyfunction]
    #[pyo3(signature = (grant_key, candidate_key, objects, current, spent, type_line, selected=None))]
    fn exile_type_allowances(
        grant_key: (String, String, u64),
        candidate_key: (String, String, u64),
        objects: Vec<String>,
        current: &str,
        spent: Vec<String>,
        type_line: &str,
        selected: Option<&str>,
    ) -> Option<Vec<String>> {
        let ids: Vec<_> = objects.iter().map(String::as_str).collect();
        let used: Vec<_> = spent.iter().map(|v| parse(v)).collect::<Option<_>>()?;
        let grant = Grant {
            resolution: &grant_key.0,
            seat: &grant_key.1,
            turn: grant_key.2,
            exile_objects: &ids,
            spent: &used,
        };
        let mut types = Vec::new();
        let mut land = false;
        for word in type_line.split('—').next()?.split_whitespace() {
            land |= word.eq_ignore_ascii_case("land");
            if let Some(kind) = parse(word) {
                types.push(kind);
            }
        }
        let candidate = Candidate {
            resolution: &candidate_key.0,
            seat: &candidate_key.1,
            turn: candidate_key.2,
            current_exile_object: current,
            land,
            spell_types: &types,
        };
        let result = match selected {
            Some(value) => grant.spend(&candidate, parse(value)?)?,
            None => grant.choices(&candidate),
        };
        Some(result.into_iter().map(name).collect())
    }

    #[pyfunction]
    fn is_type_grant_body(body: &str) -> bool {
        body.eq_ignore_ascii_case(concat!(
            "Exile the top eight cards of your library. You may put a land card from among ",
            "them onto the battlefield. Until end of turn, for each nonland card type, ",
            "you may cast a spell of that type from among the exiled cards without paying its mana cost."
        ))
    }

    pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
        module.add_function(wrap_pyfunction!(is_type_grant_body, module)?)?;
        module.add_function(wrap_pyfunction!(exile_type_allowances, module)?)?;
        Ok(())
    }
}

#[cfg(feature = "python")]
pub(crate) use python::register;
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum SpellType {
    Artifact,
    Battle,
    Creature,
    Enchantment,
    Instant,
    Kindred,
    Planeswalker,
    Sorcery,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Grant<'a> {
    pub resolution: &'a str,
    pub seat: &'a str,
    pub turn: u64,
    pub exile_objects: &'a [&'a str],
    pub spent: &'a [SpellType],
}

pub struct Candidate<'a> {
    pub resolution: &'a str,
    pub seat: &'a str,
    pub turn: u64,
    pub current_exile_object: &'a str,
    pub land: bool,
    pub spell_types: &'a [SpellType],
}

impl Grant<'_> {
    pub fn choices(&self, card: &Candidate<'_>) -> Vec<SpellType> {
        if card.land
            || card.seat != self.seat
            || card.turn != self.turn
            || card.resolution != self.resolution
            || self.resolution.is_empty()
            || card.current_exile_object.is_empty()
            || !self.exile_objects.contains(&card.current_exile_object)
        {
            return Vec::new();
        }
        let mut choices = card.spell_types.to_vec();
        choices.retain(|kind| !self.spent.contains(kind));
        choices.sort_unstable();
        choices.dedup();
        choices
    }

    pub fn spend(&self, card: &Candidate<'_>, selected: SpellType) -> Option<Vec<SpellType>> {
        if !self.choices(card).contains(&selected) {
            return None;
        }
        let mut next = self.spent.to_vec();
        next.push(selected);
        next.sort_unstable();
        Some(next)
    }
}

#[cfg(test)]
mod tests {
    use super::{Candidate, Grant, SpellType::*};

    #[test]
    fn two_artifact_creatures_require_distinct_choices() {
        let mut grant = Grant {
            resolution: "a",
            seat: "p",
            turn: 1,
            exile_objects: &["x", "y"],
            spent: &[],
        };
        let mut card = Candidate {
            resolution: "a",
            seat: "p",
            turn: 1,
            current_exile_object: "x",
            land: false,
            spell_types: &[Creature, Artifact],
        };
        assert_eq!(grant.choices(&card), [Artifact, Creature]);
        let spent = grant.spend(&card, Creature).unwrap();
        grant.spent = &spent;
        card.current_exile_object = "y";
        assert_eq!(grant.spend(&card, Creature), None);
        assert_eq!(grant.spend(&card, Artifact), Some(vec![Artifact, Creature]));
        card.land = true;
        assert!(grant.choices(&card).is_empty());
        card.land = false;
        card.current_exile_object = "y-returned";
        assert!(grant.choices(&card).is_empty());
        card.current_exile_object = "y";
        card.turn += 1;
        assert!(grant.choices(&card).is_empty());
    }
}
