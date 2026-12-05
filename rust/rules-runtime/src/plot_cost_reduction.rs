//! Controller-relative generic reduction of one Plot special-action price.

pub(crate) fn amount(text: &str) -> Option<u64> {
    let text = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase();
    let digits = text
        .strip_prefix("plotting cards from your hand costs {")?
        .strip_suffix("} less.")?;
    if digits.is_empty()
        || digits.starts_with('0')
        || !digits.bytes().all(|byte| byte.is_ascii_digit())
    {
        return None;
    }
    digits.parse().ok()
}

pub(crate) fn reduce(requirement: u64, discounts: Vec<u64>) -> u64 {
    discounts.into_iter().fold(requirement, u64::saturating_sub)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_only_positive_generic_self_plot_reduction() {
        assert_eq!(
            amount("Plotting cards from your hand costs {4} less."),
            Some(4)
        );
        for other in [
            "Plotting cards from your hand costs {G} less.",
            "Plotting cards from their hand costs {4} less.",
            "Plotting cards from your hand costs {0} less.",
            "Foretelling cards from your hand costs {4} less.",
        ] {
            assert_eq!(amount(other), None);
        }
        assert_eq!(reduce(5, vec![1, 2]), 2);
        assert_eq!(reduce(1, vec![2, 1]), 0);
    }
}
