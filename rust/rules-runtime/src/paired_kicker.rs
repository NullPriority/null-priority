//! Ordinary additional mana for two independently selectable Kicker pieces.

type ManaPrice = [u64; 7];
type PaidPrice = (u8, ManaPrice);

pub fn paired_kicker_extra_costs(first: ManaPrice, second: ManaPrice) -> Option<Vec<PaidPrice>> {
    if first == second || first == [0; 7] || second == [0; 7] {
        return None;
    }
    let mut total = [0; 7];
    for (index, amount) in total.iter_mut().enumerate() {
        *amount = first[index].checked_add(second[index])?;
    }
    Some(vec![(1, first), (2, second), (3, total)])
}

#[cfg(feature = "python")]
pub mod python {
    use pyo3::prelude::*;

    #[pyfunction]
    pub fn paired_kicker_extra_costs(
        first: super::ManaPrice,
        second: super::ManaPrice,
    ) -> Option<Vec<super::PaidPrice>> {
        super::paired_kicker_extra_costs(first, second)
    }
}

#[cfg(test)]
mod tests {
    use super::paired_kicker_extra_costs;

    #[test]
    fn retains_the_individual_prices_and_their_checked_sum() {
        let green = [0, 0, 0, 0, 0, 1, 0];
        let blue_plus_one = [1, 0, 1, 0, 0, 0, 0];
        assert_eq!(
            paired_kicker_extra_costs(green, blue_plus_one),
            Some(vec![
                (1, green),
                (2, blue_plus_one),
                (3, [1, 0, 1, 0, 0, 1, 0]),
            ]),
        );
        assert_eq!(paired_kicker_extra_costs(green, green), None);
        assert_eq!(
            paired_kicker_extra_costs([u64::MAX, 0, 0, 0, 0, 0, 0], [1, 0, 0, 0, 0, 0, 0]),
            None,
        );
    }
}
