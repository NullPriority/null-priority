//! Two complete, independent Oracle sentences with top-level punctuation.

/// Retain the actor of the second instruction. Shared implicit subjects
/// require the bound-program grammar instead.
#[cfg_attr(feature = "python", pyo3::pyfunction)]
pub(crate) fn independent_clause_separator(sentence: &str) -> Option<&'static str> {
    let text = sentence.to_ascii_lowercase();
    let text = text.strip_suffix('.')?;
    if let Some((look, draw)) = text.split_once(", then ") {
        if look.starts_with("surveil ")
            && draw.starts_with("draw ")
            && (draw.ends_with(" card") || draw.ends_with(" cards"))
        {
            return Some(", then ");
        }
    }
    let (first, second) = text.split_once(" and ")?;
    let loss = first.starts_with("target player loses ") && first.ends_with(" life");
    let damage = first.contains(" deals ") && first.ends_with(" damage to each opponent");
    ((loss || damage) && second.starts_with("you gain ") && second.ends_with(" life"))
        .then_some(" and ")
}

#[cfg(test)]
mod tests {
    use super::independent_clause_separator as separator;

    #[test]
    fn independent_actions_only() {
        assert_eq!(
            separator("Surveil 2, then draw two cards."),
            Some(", then ")
        );
        assert_eq!(
            separator("Target player loses 2 life and you gain 2 life."),
            Some(" and ")
        );
        assert_eq!(
            separator("Target player loses 2 life and draws a card."),
            None
        );
        assert_eq!(
            separator("Surveil 2, then that player draws two cards."),
            None
        );
    }
}

fn is_token_declaration_end(clause: &str) -> bool {
    let folded = clause.to_ascii_lowercase();
    folded.starts_with("create ")
        && (folded.ends_with(" with \"this token can't block.\"")
            || folded.ends_with(" with \"this token can't be blocked.\""))
}

#[cfg_attr(feature = "python", pyo3::pyfunction)]
pub(crate) fn source_counter_and_opponent_damage_subject(text: &str) -> Option<&str> {
    const PREFIX: &str = "put a +1/+1 counter on ";
    const SUFFIX: &str = " and it deals 1 damage to each opponent.";
    let prefix = text.get(..PREFIX.len())?;
    let suffix_index = text.len().checked_sub(SUFFIX.len())?;
    let suffix = text.get(suffix_index..)?;
    if !prefix.eq_ignore_ascii_case(PREFIX) || !suffix.eq_ignore_ascii_case(SUFFIX) {
        return None;
    }
    let subject = text.get(PREFIX.len()..suffix_index)?;
    (!subject.is_empty()).then_some(subject)
}

#[cfg_attr(feature = "python", pyo3::pyfunction)]
pub(crate) fn split_fixed_effect_sentences(text: &str) -> Option<(String, String)> {
    let normalized = text.trim();
    if !normalized.ends_with('.') {
        return None;
    }

    let mut clauses = Vec::with_capacity(2);
    let mut start = 0;
    let mut parenthetical_depth = 0_usize;
    let mut quoted = false;
    for (index, character) in normalized.char_indices() {
        let end = index + character.len_utf8();
        let next = normalized[end..].chars().next();
        let boundary = match character {
            '"' => {
                quoted = !quoted;
                !quoted
                    && parenthetical_depth == 0
                    && next.is_some_and(char::is_whitespace)
                    && is_token_declaration_end(normalized[start..end].trim())
            }
            _ if quoted => false,
            '(' => {
                parenthetical_depth += 1;
                false
            }
            ')' => {
                parenthetical_depth = parenthetical_depth.checked_sub(1)?;
                false
            }
            '.' => parenthetical_depth == 0 && next.is_none_or(char::is_whitespace),
            _ => false,
        };
        if boundary {
            clauses.push(normalized[start..end].trim());
            start = end;
        }
    }
    if quoted || parenthetical_depth != 0 || !normalized[start..].trim().is_empty() {
        return None;
    }
    let [first, second]: [&str; 2] = clauses.try_into().ok()?;
    Some((first.to_owned(), second.to_owned()))
}
