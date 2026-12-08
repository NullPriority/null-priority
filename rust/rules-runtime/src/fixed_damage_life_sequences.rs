//! A fixed damage instruction followed by independent fixed life gain.

fn positive_digits(text: &str) -> bool {
    !text.is_empty() && !text.starts_with('0') && text.bytes().all(|byte| byte.is_ascii_digit())
}

fn is_fixed_damage(text: &str) -> bool {
    text.match_indices(" deals ").any(|(subject_end, verb)| {
        subject_end > 0
            && text[subject_end + verb.len()..]
                .split_once(" damage to ")
                .is_some_and(|(amount, target)| {
                    positive_digits(amount) && !target.is_empty() && !target.contains('.')
                })
    })
}

fn clause_spans(text: &str, allow_sentences: bool) -> Option<(&str, &str)> {
    let material = text.strip_suffix(" life.")?;
    let (damage, gain) = material
        .rsplit_once(" and you gain ")
        .filter(|(damage, gain)| is_fixed_damage(damage) && positive_digits(gain))
        .or_else(|| {
            let (damage, gain) = material.rsplit_once(". you gain ")?;
            (allow_sentences && is_fixed_damage(damage) && positive_digits(gain))
                .then_some((damage, gain))
        })?;
    Some((damage, gain))
}

#[cfg_attr(feature = "python", pyo3::pyfunction)]
pub(crate) fn split_fixed_damage_life_clauses(
    material: &str,
    outer: &str,
    allow_sentences: bool,
) -> Option<(String, String)> {
    let normalized = material.to_ascii_lowercase();
    let (damage, gain) = clause_spans(&normalized, allow_sentences)?;
    if material != outer {
        clause_spans(&outer.to_ascii_lowercase(), allow_sentences)?;
    }
    Some((
        format!("{}.", &material[..damage.len()]),
        format!("You gain {gain} life."),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_requested_context_takes_two_sentences() {
        let sentences = "It deals 2 damage to target creature. You gain 3 life.";
        assert_eq!(
            split_fixed_damage_life_clauses(sentences, sentences, false),
            None
        );
        let conjunction = "It deals 2 damage to target creature and you gain 3 life.";
        let expected = Some((
            "It deals 2 damage to target creature.".into(),
            "You gain 3 life.".into(),
        ));
        assert_eq!(
            split_fixed_damage_life_clauses(conjunction, conjunction, false),
            expected
        );
        assert_eq!(
            split_fixed_damage_life_clauses(sentences, sentences, true),
            expected
        );
    }

    #[test]
    fn dependent_life_nested_results_and_extra_sentences_stay_outside() {
        for text in [
            "It deals 2 damage to target creature. You gain that much life.",
            "It deals X damage to target creature. You gain 3 life.",
            "It deals 2 damage to target creature. You gain 3 life. Draw a card.",
            "It deals 2 damage to target creature. You gain 3 life for each player.",
        ] {
            assert_eq!(split_fixed_damage_life_clauses(text, text, true), None);
        }
        let quoted = "Create a token with \"It deals 2 damage to target creature. You gain 3 life.";
        assert_eq!(
            split_fixed_damage_life_clauses(quoted, "Create a token with ", true),
            None
        );
    }
}
