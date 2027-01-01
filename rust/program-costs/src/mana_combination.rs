//! Canonical validation, expansion, and recognition for multi-unit mana combinations.

use std::collections::BTreeSet;

use super::{ManaBundle, ManaColor, ManaColorDomain};

/// Upper bound on distinct bundle modes emitted by a single combination mana output.
/// Covers all standard five-color combinations up to five mana (`C(9, 5) = 126`).
pub const MAX_COMBINATION_MODES: usize = 256;

const COLOR_SYMBOLS: [char; 6] = ['W', 'U', 'B', 'R', 'G', 'C'];

fn gcd(mut a: usize, mut b: usize) -> usize {
    while b != 0 {
        let rem = a % b;
        a = b;
        b = rem;
    }
    a
}

fn checked_binomial(n: usize, k: usize) -> Option<usize> {
    if k > n {
        return Some(0);
    }
    let k = k.min(n - k);
    let mut result: usize = 1;
    for i in 0..k {
        let num = n - i;
        let den = i + 1;
        let g_res = gcd(result, den);
        result /= g_res;
        let den_rem = den / g_res;
        let g_num = gcd(num, den_rem);
        let den_final = den_rem / g_num;
        if den_final != 1 {
            return None;
        }
        result = result.checked_mul(num / g_num)?;
    }
    Some(result)
}

/// Returns the exact number of bundles for `(color_count, amount, distinct_colors)`,
/// or `None` when parameters are out of range, overflow, or exceed `MAX_COMBINATION_MODES`.
pub fn combination_bundle_count(
    color_count: usize,
    amount: u32,
    distinct_colors: bool,
) -> Option<usize> {
    if color_count < 2 || amount < 2 {
        return None;
    }
    let k = usize::try_from(amount).ok()?;
    let n = if distinct_colors {
        if k > color_count {
            return None;
        }
        color_count
    } else {
        color_count.checked_add(k)?.checked_sub(1)?
    };
    let count = checked_binomial(n, k)?;
    (count >= 2 && count <= MAX_COMBINATION_MODES).then_some(count)
}

/// Validates a `ManaOutput::Combination` specification.
pub fn validate_combination(
    amount: u32,
    domain: &ManaColorDomain,
    distinct_colors: bool,
) -> Result<(), &'static str> {
    if amount < 2 {
        return Err("combination mana amount must be at least 2");
    }
    domain.validate()?;
    match domain {
        ManaColorDomain::FixedColors(colors) => {
            if colors.len() < 2 {
                return Err("combination mana requires at least two colors in domain");
            }
            if combination_bundle_count(colors.len(), amount, distinct_colors).is_none() {
                return Err("combination mana parameters are infeasible or exceed mode bound");
            }
            Ok(())
        }
        ManaColorDomain::CommanderIdentity => {
            if combination_bundle_count(5, amount, distinct_colors).is_none() {
                return Err("commander-identity combination mana exceeds feasible mode bound");
            }
            Ok(())
        }
        ManaColorDomain::QueryColors { .. } => {
            Err("combination mana does not support dynamic query color domains")
        }
    }
}

fn fill_distinct(
    colors: &[ManaColor],
    start_idx: usize,
    remaining: usize,
    current: &mut ManaBundle,
    out: &mut Vec<ManaBundle>,
) {
    if remaining == 0 {
        out.push(*current);
        return;
    }
    if colors.len() - start_idx < remaining {
        return;
    }
    for idx in start_idx..=(colors.len() - remaining) {
        let slot = colors[idx].index();
        current[slot] = 1;
        fill_distinct(colors, idx + 1, remaining - 1, current, out);
        current[slot] = 0;
    }
}

fn fill_with_repeats(
    colors: &[ManaColor],
    color_idx: usize,
    remaining: u32,
    current: &mut ManaBundle,
    out: &mut Vec<ManaBundle>,
) {
    if color_idx + 1 == colors.len() {
        let slot = colors[color_idx].index();
        current[slot] = remaining;
        out.push(*current);
        current[slot] = 0;
        return;
    }
    let slot = colors[color_idx].index();
    for take in (0..=remaining).rev() {
        current[slot] = take;
        fill_with_repeats(colors, color_idx + 1, remaining - take, current, out);
    }
    current[slot] = 0;
}

/// Deterministically expands `(amount, domain_colors, distinct_colors)` into its full,
/// duplicate-free set of canonical `ManaBundle` values.
pub fn expand_combination_bundles(
    amount: u32,
    domain_colors: &[ManaColor],
    distinct_colors: bool,
) -> Result<Vec<ManaBundle>, &'static str> {
    if domain_colors.len() < 2 || !domain_colors.windows(2).all(|pair| pair[0] < pair[1]) {
        return Err("combination mana color domain must have at least two strictly sorted colors");
    }
    let expected = combination_bundle_count(domain_colors.len(), amount, distinct_colors)
        .ok_or("combination mana parameters are infeasible or exceed mode bound")?;
    let mut out = Vec::with_capacity(expected);
    let mut current = [0u32; 6];
    if distinct_colors {
        let remaining = usize::try_from(amount).map_err(|_| "combination mana amount overflow")?;
        fill_distinct(domain_colors, 0, remaining, &mut current, &mut out);
    } else {
        fill_with_repeats(domain_colors, 0, amount, &mut current, &mut out);
    }
    if out.len() != expected {
        return Err("combination mana expansion produced an unexpected bundle count");
    }
    Ok(out)
}

/// Bijectively recognizes a complete multi-unit combination bundle set.
///
/// Returns `Some((amount, domain, distinct_colors))` only when:
/// - `bundles` has at least two distinct, positive bundles;
/// - every bundle sums to the same `amount >= 2`;
/// - the union of nonzero slots has at least two colors;
/// - `bundles` matches the exact full expansion of either all distinct-color subsets
///   (`distinct_colors = true`) or all multisets with replacement (`distinct_colors = false`).
pub fn infer_combination_output(bundles: &[ManaBundle]) -> Option<(u32, ManaColorDomain, bool)> {
    if bundles.len() < 2 {
        return None;
    }
    let mut amount: Option<u32> = None;
    let mut used = [false; 6];
    let mut distinct_colors = true;
    let mut seen = BTreeSet::new();
    for &bundle in bundles {
        let total = bundle
            .into_iter()
            .try_fold(0u32, |acc, q| acc.checked_add(q))?;
        if total < 2 {
            return None;
        }
        match amount {
            None => amount = Some(total),
            Some(expected) if expected != total => return None,
            Some(_) => {}
        }
        if !seen.insert(bundle) {
            return None;
        }
        for (idx, &q) in bundle.iter().enumerate() {
            if q > 0 {
                used[idx] = true;
                if q > 1 {
                    distinct_colors = false;
                }
            }
        }
    }
    let amount = amount?;
    let colors: Vec<ManaColor> = ManaColor::ALL
        .into_iter()
        .filter(|color| used[color.index()])
        .collect();
    if colors.len() < 2 {
        return None;
    }
    let expected_count = combination_bundle_count(colors.len(), amount, distinct_colors)?;
    if expected_count != bundles.len() {
        return None;
    }
    let expanded = expand_combination_bundles(amount, &colors, distinct_colors).ok()?;
    if !expanded.into_iter().all(|bundle| seen.contains(&bundle)) {
        return None;
    }
    Some((
        amount,
        ManaColorDomain::FixedColors(colors),
        distinct_colors,
    ))
}

/// Formats a mana bundle as compact mana symbols (for example `{W}{U}` or `{R}{R}{G}`).
pub fn format_mana_bundle(bundle: ManaBundle) -> String {
    let mut out = String::new();
    for (idx, &count) in bundle.iter().enumerate() {
        let sym = COLOR_SYMBOLS[idx];
        for _ in 0..count {
            out.push('{');
            out.push(sym);
            out.push('}');
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn five_colors() -> Vec<ManaColor> {
        ManaColor::ALL[..5].to_vec()
    }

    #[test]
    fn expands_and_infers_all_standard_combination_shapes() {
        let cases: Vec<(u32, Vec<ManaColor>, bool, usize)> = vec![
            (2, five_colors(), true, 10),
            (2, five_colors(), false, 15),
            (
                2,
                vec![ManaColor::Blue, ManaColor::Black, ManaColor::Red],
                false,
                6,
            ),
            (3, vec![ManaColor::Red, ManaColor::Green], false, 4),
            (3, five_colors(), false, 35),
            (4, five_colors(), false, 70),
            (5, five_colors(), false, 126),
        ];

        for (amount, colors, distinct_colors, expected_len) in cases {
            assert_eq!(
                combination_bundle_count(colors.len(), amount, distinct_colors),
                Some(expected_len)
            );
            let bundles = expand_combination_bundles(amount, &colors, distinct_colors)
                .expect("valid combination should expand");
            assert_eq!(bundles.len(), expected_len);
            let unique: BTreeSet<ManaBundle> = bundles.iter().copied().collect();
            assert_eq!(unique.len(), expected_len);
            for bundle in &bundles {
                assert_eq!(bundle.iter().copied().sum::<u32>(), amount);
                if distinct_colors {
                    assert!(bundle.iter().all(|&q| q <= 1));
                }
                for color in ManaColor::ALL {
                    if !colors.contains(&color) {
                        assert_eq!(bundle[color.index()], 0);
                    }
                }
            }
            let inferred = infer_combination_output(&bundles)
                .expect("full canonical expansion should roundtrip");
            assert_eq!(
                inferred,
                (
                    amount,
                    ManaColorDomain::FixedColors(colors),
                    distinct_colors
                )
            );
        }
    }

    #[test]
    fn rejects_incomplete_duplicate_mixed_and_single_color_sets() {
        let mut pairs = expand_combination_bundles(2, &five_colors(), true).expect("pairs");
        pairs.pop();
        assert!(infer_combination_output(&pairs).is_none());

        let mut dup =
            expand_combination_bundles(3, &[ManaColor::Red, ManaColor::Green], false).expect("rg3");
        dup.push(dup[0]);
        assert!(infer_combination_output(&dup).is_none());

        let single_color_triples = vec![
            [3, 0, 0, 0, 0, 0],
            [0, 3, 0, 0, 0, 0],
            [0, 0, 3, 0, 0, 0],
            [0, 0, 0, 3, 0, 0],
            [0, 0, 0, 0, 3, 0],
        ];
        assert!(infer_combination_output(&single_color_triples).is_none());

        let mixed_totals = vec![[1, 1, 0, 0, 0, 0], [0, 0, 1, 1, 1, 0]];
        assert!(infer_combination_output(&mixed_totals).is_none());

        let single_unit_pairs = vec![[1, 0, 0, 0, 0, 0], [0, 1, 0, 0, 0, 0]];
        assert!(infer_combination_output(&single_unit_pairs).is_none());

        let zero_bundle = vec![[0, 0, 0, 0, 0, 0], [1, 1, 0, 0, 0, 0]];
        assert!(infer_combination_output(&zero_bundle).is_none());

        let mut extra_amount =
            expand_combination_bundles(3, &[ManaColor::Red, ManaColor::Green], false).expect("rg3");
        extra_amount.push([0, 0, 0, 2, 0, 0]);
        assert!(infer_combination_output(&extra_amount).is_none());

        // Single bundle for distinct pair of two colors stays a FixedBundle.
        assert!(infer_combination_output(&[[1, 1, 0, 0, 0, 0]]).is_none());
    }

    #[test]
    fn validates_bounds_and_formats_bundles() {
        assert!(
            validate_combination(2, &ManaColorDomain::FixedColors(five_colors()), true).is_ok()
        );
        assert!(
            validate_combination(5, &ManaColorDomain::FixedColors(five_colors()), false).is_ok()
        );
        assert!(
            validate_combination(1, &ManaColorDomain::FixedColors(five_colors()), false).is_err()
        );
        assert!(
            validate_combination(
                2,
                &ManaColorDomain::FixedColors(vec![ManaColor::Green]),
                false
            )
            .is_err()
        );
        assert!(
            validate_combination(6, &ManaColorDomain::FixedColors(five_colors()), true).is_err()
        );
        // C(5 + 7 - 1, 7) = C(11, 7) = 330 > MAX_COMBINATION_MODES (256).
        assert!(
            validate_combination(7, &ManaColorDomain::FixedColors(five_colors()), false).is_err()
        );
        assert!(validate_combination(2, &ManaColorDomain::CommanderIdentity, true).is_ok());
        assert!(validate_combination(6, &ManaColorDomain::CommanderIdentity, true).is_err());

        assert_eq!(format_mana_bundle([1, 1, 0, 0, 0, 0]), "{W}{U}");
        assert_eq!(format_mana_bundle([0, 0, 0, 2, 1, 0]), "{R}{R}{G}");
        assert_eq!(format_mana_bundle([0, 0, 0, 0, 0, 1]), "{C}");
    }
}
