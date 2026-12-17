//! Ordinary additional mana for two independently selectable Kicker pieces.

type ManaPrice = [u64; 7];
type PaidPrice = (u8, ManaPrice);

pub fn paired_kicker_extra_costs(first: ManaPrice, second: ManaPrice) -> Option<Vec<PaidPrice>> {
    if first == second {
        return None;
    }
    ordinal_costs(first, second)
}

fn ordinal_costs(first: ManaPrice, second: ManaPrice) -> Option<Vec<PaidPrice>> {
    if first == [0; 7] || second == [0; 7] {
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
    #[pyo3(signature = (first, second, *, ordinal_links=false))]
    pub fn paired_kicker_extra_costs(
        first: super::ManaPrice,
        second: super::ManaPrice,
        ordinal_links: bool,
    ) -> Option<Vec<super::PaidPrice>> {
        if ordinal_links {
            super::ordinal_costs(first, second)
        } else {
            super::paired_kicker_extra_costs(first, second)
        }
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
            super::ordinal_costs(green, green),
            Some(vec![(1, green), (2, green), (3, [0, 0, 0, 0, 0, 2, 0])]),
        );
        assert_eq!(
            super::ordinal_costs(green, blue_plus_one),
            paired_kicker_extra_costs(green, blue_plus_one),
        );
        assert_eq!(super::ordinal_costs(green, [0; 7]), None);
        assert_eq!(super::ordinal_costs([u64::MAX; 7], [u64::MAX; 7]), None);
        assert_eq!(
            paired_kicker_extra_costs([u64::MAX, 0, 0, 0, 0, 0, 0], [1, 0, 0, 0, 0, 0, 0]),
            None,
        );
    }
}
