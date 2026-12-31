//! Closed source production for an exact, mandatory creature sacrifice.

pub fn announced_creature_sacrifice(text: &str) -> Option<(&'static str, &'static str)> {
    let clause = text.strip_suffix('.').unwrap_or(text);
    clause
        .eq_ignore_ascii_case("As an additional cost to cast this spell, sacrifice X creatures")
        .then_some(("sacrifice_cards", "x"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sacx_kernel() {
        let prefix = "As an additional cost to cast this spell, ";
        for (body, expected) in [
            ("sacrifice X creatures.", Some(("sacrifice_cards", "x"))),
            ("sacrifice up to X creatures.", None),
            ("sacrifice X artifacts.", None),
            ("sacrifice X other creatures.", None),
        ] {
            assert_eq!(
                announced_creature_sacrifice(&format!("{prefix}{body}")),
                expected
            );
        }
    }
}
