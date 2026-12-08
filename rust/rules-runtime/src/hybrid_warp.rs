//! Fixed two-color hybrid price of the Warp casting lifecycle.

fn hybrid_warp_price(oracle_line: &str) -> Option<(String, [char; 2])> {
    let line = oracle_line.trim();
    let line = line.strip_suffix('.').unwrap_or(line);
    let (keyword, printed) = line.split_once(char::is_whitespace)?;
    if !keyword.eq_ignore_ascii_case("Warp") {
        return None;
    }
    let printed = printed.trim();
    let price = match printed.split_once(char::is_whitespace) {
        Some((cost, reminder))
            if reminder.trim_start().starts_with('(') && reminder.ends_with(')') =>
        {
            cost
        }
        Some(_) => return None,
        None => printed,
    };
    let upper = price.to_ascii_uppercase();
    let bytes = upper.as_bytes();
    let [b'{', first, b'/', second, b'}'] = bytes else {
        return None;
    };
    if first == second || !b"WUBRG".contains(first) || !b"WUBRG".contains(second) {
        return None;
    }
    let colors = [char::from(*first), char::from(*second)];
    Some((upper, colors))
}

#[cfg(feature = "python")]
pub mod python {
    use pyo3::prelude::*;

    #[pyfunction]
    pub fn native_hybrid_warp_price(oracle_line: &str) -> Option<(String, [String; 2])> {
        super::hybrid_warp_price(oracle_line)
            .map(|(cost, colors)| (cost, colors.map(|color| color.to_string())))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn checks_a_single_printed_two_color_warp_symbol_and_optional_reminder() {
        assert_eq!(
            hybrid_warp_price("Warp {U/R} (A reminder.)"),
            Some(("{U/R}".into(), ['U', 'R'])),
        );
        for malformed in [
            "Warp {U/U}",
            "Warp {U/P}",
            "Warp {2/U}",
            "Warp {U/R}{2}",
            "Dash {U/R}",
            "Warp {U/R} (open",
        ] {
            assert_eq!(hybrid_warp_price(malformed), None);
        }
    }
}
