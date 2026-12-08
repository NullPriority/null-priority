//! Closed fixed and committed-cast Amass operand grammar.

pub(crate) fn fixed_body(normalized: &str) -> Option<(&str, &str)> {
    let text = normalized.strip_suffix('.').unwrap_or(normalized);
    let (verb, operands) = text.split_once(' ')?;
    if !verb.eq_ignore_ascii_case("amass") {
        return None;
    }
    let (subtype, count) = operands.rsplit_once(' ')?;
    (!subtype.is_empty() && !count.is_empty()).then_some((subtype, count))
}

pub(crate) fn fixed_count_word(text: &str) -> bool {
    matches!(
        text,
        "a" | "one"
            | "two"
            | "three"
            | "four"
            | "five"
            | "six"
            | "seven"
            | "eight"
            | "nine"
            | "ten"
    )
}

pub(crate) fn cast_body(normalized: &str) -> Option<&str> {
    let subtype = normalized
        .strip_prefix("amass ")?
        .strip_suffix(" x, where x is that spell's mana value.")?;
    (!subtype.is_empty()).then_some(subtype)
}

pub(crate) fn subtype_surfaces(normalized: &str) -> Vec<String> {
    let mut surfaces = vec![normalized.to_owned()];
    if let Some(stem) = normalized.strip_suffix("ies") {
        surfaces.push(format!("{stem}y"));
    }
    if let Some(stem) = normalized.strip_suffix("ves") {
        surfaces.push(format!("{stem}f"));
        surfaces.push(format!("{stem}fe"));
    }
    if let Some(stem) = normalized.strip_suffix('s') {
        surfaces.push(stem.to_owned());
    }
    surfaces
}

pub(crate) fn plural_suffix(subtype: &str) -> (&str, &'static str) {
    if let Some(stem) = subtype.strip_suffix('y') {
        if stem
            .chars()
            .next_back()
            .is_some_and(|letter| !"aeiou".contains(letter))
        {
            return (stem, "ies");
        }
    }
    if let Some(stem) = subtype
        .strip_suffix("fe")
        .or_else(|| subtype.strip_suffix('f'))
    {
        return (stem, "ves");
    }
    if subtype.ends_with(['s', 'x', 'z']) || subtype.ends_with("ch") || subtype.ends_with("sh") {
        return (subtype, "es");
    }
    (subtype, "s")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_cast_operand_stays_distinct_from_fixed_count() {
        assert_eq!(
            cast_body("amass wolves x, where x is that spell's mana value."),
            Some("wolves")
        );
        assert_eq!(
            cast_body("amass wolves x, where x is your spell count."),
            None
        );
        assert_eq!(
            fixed_body("Amass Sea Serpents three."),
            Some(("Sea Serpents", "three"))
        );
        assert!(!fixed_count_word("x"));
    }

    #[test]
    fn pinned_lexical_surface_can_disambiguate_old_plurals() {
        assert_eq!(
            subtype_surfaces("wolves"),
            ["wolves", "wolf", "wolfe", "wolve"]
        );
        assert_eq!(plural_suffix("wolf"), ("wol", "ves"));
        assert_eq!(plural_suffix("dryad"), ("dryad", "s"));
    }
}
