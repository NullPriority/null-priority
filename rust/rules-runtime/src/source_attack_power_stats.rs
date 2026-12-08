//! One source attack occurrence gated by a fixed public creature power threshold.

pub(crate) struct AttackPowerStatClause<'a> {
    pub source: &'a str,
    pub result_source: &'a str,
    pub threshold: u16,
    pub power: i64,
    pub toughness: i64,
}

fn split_term<'a>(text: &'a str, needle: &str) -> Option<(&'a str, &'a str)> {
    text.char_indices().find_map(|(offset, _)| {
        text.get(offset..offset + needle.len())
            .filter(|part| part.eq_ignore_ascii_case(needle))
            .map(|_| (&text[..offset], &text[offset + needle.len()..]))
    })
}

fn source_subject(text: &str) -> Option<(&str, &str)> {
    let (opening, rest) = text.split_once(' ')?;
    (opening.eq_ignore_ascii_case("whenever") || opening.eq_ignore_ascii_case("when"))
        .then(|| split_term(rest, " attacks while you control a creature with power "))
        .flatten()
}

fn conventional_integer(text: &str) -> bool {
    !text.is_empty()
        && text.bytes().all(|byte| byte.is_ascii_digit())
        && (text == "0" || !text.starts_with('0'))
}

fn exact_signed_stat(value: &str) -> Option<i64> {
    let rest = value
        .strip_prefix('+')
        .or_else(|| value.strip_prefix('-'))?;
    if conventional_integer(rest) {
        value.parse::<i64>().ok()
    } else {
        None
    }
}

pub(crate) fn source_attack_power_stat_clause(text: &str) -> Option<AttackPowerStatClause<'_>> {
    let (source, rest) = source_subject(text)?;
    let (threshold, body) = split_term(rest, " or greater, ")?;
    if source.is_empty() || !conventional_integer(threshold) || threshold.len() > 3 {
        return None;
    }
    let (result_source, rest) = split_term(body, " gets ")?;
    let stats_body = rest.strip_suffix('.').unwrap_or(rest);
    let (stats, after_stats) = split_term(stats_body, " until end of turn")?;
    let (power, toughness) = stats.split_once('/')?;
    let (power, toughness) = (exact_signed_stat(power)?, exact_signed_stat(toughness)?);
    if result_source.is_empty() || !after_stats.is_empty() || power == 0 && toughness == 0 {
        return None;
    }
    Some(AttackPowerStatClause {
        source,
        result_source,
        threshold: threshold.parse().ok()?,
        power,
        toughness,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn attack_power_public_scope_keeps_both_source_subjects_and_fixed_stats() {
        let text = "When Gale Sentry attacks while you control a creature with power 5 or greater, this creature gets +1/+3 until end of turn.";
        let plan = source_attack_power_stat_clause(text).unwrap();
        assert_eq!(
            (
                plan.source,
                plan.result_source,
                plan.threshold,
                plan.power,
                plan.toughness
            ),
            ("Gale Sentry", "this creature", 5, 1, 3)
        );
        assert!(
            source_attack_power_stat_clause(&text.replace("attacks while", "attacks, if"))
                .is_none()
        );
        assert!(
            source_attack_power_stat_clause(
                &text.replace("until end of turn.", "until end of turn. Draw a card.")
            )
            .is_none()
        );
        assert!(source_attack_power_stat_clause(&text.replace("+1/+3", "+0/+0")).is_none());
    }
}
