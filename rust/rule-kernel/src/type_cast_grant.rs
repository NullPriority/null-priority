//! One allowance per nonland spell type, scoped to one resolving effect.
//! Supply the prospective spell's types after face selection.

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
