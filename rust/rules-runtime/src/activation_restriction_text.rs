//! Separate intrinsic activation usage from a fully represented printed timing clause.

const ONLY: &str = "activate only ";
const TWICE: &str = "activate no more than twice each turn.";

pub(crate) fn attached_restriction(normalized: &str) -> Option<(&'static str, &str)> {
    if normalized.ends_with(". activate no more than twice each turn.") {
        return Some(("twice", ""));
    }
    normalized
        .rsplit_once(ONLY)
        .map(|(_, rest)| ("conditions", rest))
}

pub(crate) fn restriction_prefix(text: &str) -> Option<&str> {
    for (offset, letter) in text.char_indices() {
        if offset == 0 || !letter.is_whitespace() || text[..offset].contains('\n') {
            continue;
        }
        let tail = text[offset..].trim_start();
        let is_only = tail
            .get(..ONLY.len())
            .is_some_and(|prefix| prefix.eq_ignore_ascii_case(ONLY));
        if is_only || tail.eq_ignore_ascii_case(TWICE) {
            return Some(text[..offset].trim());
        }
    }
    None
}

pub(crate) fn complete_representation(
    actual: Option<&str>,
    printed: Option<&str>,
    timing: bool,
    conditions: bool,
) -> bool {
    timing
        && conditions
        && (actual == printed || actual == Some("exhaust_once") && printed.is_none())
}

pub(crate) fn sacrifice_damage_material(text: &str) -> Option<&str> {
    const PREFIX: &str = "it deals ";
    const RESULT: &str = "damage to target creature with flying";
    const REMOVAL: &str = "that creature loses flying until end of turn";
    let (head, rest) = text.split_at_checked(PREFIX.len())?;
    if !head.eq_ignore_ascii_case(PREFIX) {
        return None;
    }
    let (amount, rest) = rest.split_once(' ')?;
    if amount.starts_with('0')
        || amount.is_empty()
        || !amount.bytes().all(|byte| byte.is_ascii_digit())
    {
        return None;
    }
    let (damage, result) = rest.split_at_checked(RESULT.len())?;
    if !damage.eq_ignore_ascii_case(RESULT) {
        return None;
    }
    let follows = result.strip_prefix(". ").or_else(|| {
        let (head, rest) = result.split_at_checked(5)?;
        head.eq_ignore_ascii_case(" and ").then_some(rest)
    })?;
    follows
        .strip_suffix('.')
        .unwrap_or(follows)
        .eq_ignore_ascii_case(REMOVAL)
        .then(|| &text[3..])
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn printed_turn_restriction_and_intrinsic_usage_are_independent() {
        assert!(complete_representation(
            Some("exhaust_once"),
            None,
            true,
            true
        ));
        assert!(!complete_representation(
            Some("exhaust_once"),
            Some("twice_per_turn"),
            true,
            true
        ));
        assert!(!complete_representation(
            Some("exhaust_once"),
            None,
            true,
            false
        ));
        assert!(!complete_representation(
            Some("power_up_once"),
            None,
            true,
            true
        ));
        assert_eq!(
            restriction_prefix("Move a marker. Activate only during your turn."),
            Some("Move a marker.")
        );
        assert_eq!(
            restriction_prefix("Move a marker. Activate no more than twice each turn."),
            Some("Move a marker.")
        );
    }

    #[test]
    fn sacrifice_pronoun_keeps_its_original_result_clause() {
        let body = "It deals 2 damage to target creature with flying and that creature loses flying until end of turn.";
        assert_eq!(sacrifice_damage_material(body), Some(&body[3..]));
        assert_eq!(
            sacrifice_damage_material(&body.replace("2 damage", "02 damage")),
            None
        );
    }
}
