pub fn retained_power_total(powers: Vec<i64>) -> Option<u64> {
    let total: i128 = powers.into_iter().map(i128::from).sum();
    u64::try_from(total.max(0)).ok()
}

#[derive(Clone, Copy)]
pub enum Production {
    Attack,
    TurnFaceUp,
    CombatDamage,
    AttackingPower,
}

impl Production {
    pub fn amount(self, committed: Option<u64>) -> Option<u64> {
        match (self, committed) {
            (Self::Attack, None) => Some(1),
            (Self::AttackingPower, Some(n)) => Some(n),
            (Self::TurnFaceUp, None) => Some(2),
            (Self::CombatDamage, Some(n)) if n > 0 => Some(n),
            _ => None,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::Production::*;

    #[test]
    fn retain_kernel() {
        assert_eq!(super::retained_power_total(vec![6, -2]), Some(4));
        assert_eq!(super::retained_power_total(vec![-3]), Some(0));
        assert_eq!(AttackingPower.amount(Some(0)), Some(0));
        assert_eq!(Attack.amount(None), Some(1));
        assert_eq!(TurnFaceUp.amount(None), Some(2));
        assert_eq!(CombatDamage.amount(Some(17)), Some(17));
        assert_eq!(CombatDamage.amount(None), None);
        assert_eq!(CombatDamage.amount(Some(0)), None);
        assert_eq!(Attack.amount(Some(1)), None);
        assert_eq!(TurnFaceUp.amount(Some(2)), None);
    }
}
