//! Closed vocabulary and Python host adapter for source-counter cast comparisons.

pub const FIELD: &str = "cast_mana_value_matches_source_counter";
pub const CAPABILITY: &str = "trigger.condition.cast_mana_value_source_counter";
pub const CAST_EVENT_CAPABILITY: &str = "trigger.event.normalized_spell_cast";
pub const CONDITION_FIELDS: [&str; 5] = ["field", "op", "value", "schema_version", "counter"];
pub const CAST_PATTERN: &str = concat!(
    r"Whenever a player casts a spell with mana value equal to the number of ",
    r"(?P<counter>[A-Za-z][A-Za-z0-9 -]{0,39}) counters on this ",
    r"(?:artifact|creature|enchantment|permanent), (?P<body>.+)"
);

pub fn is_canonical_counter_name(name: &str) -> bool {
    let mut bytes = name.bytes();
    if name.len() > 40 || !bytes.next().is_some_and(|byte| byte.is_ascii_lowercase()) {
        return false;
    }
    let mut after_separator = false;
    for byte in bytes {
        if byte.is_ascii_lowercase() || byte.is_ascii_digit() {
            after_separator = false;
        } else if matches!(byte, b' ' | b'-') && !after_separator {
            after_separator = true;
        } else {
            return false;
        }
    }
    !after_separator
}

#[cfg(test)]
mod tests {
    use super::is_canonical_counter_name;

    #[test]
    fn counter_vocabulary_requires_canonical_ascii_words_and_separators() {
        assert!(is_canonical_counter_name("charge"));
        assert!(is_canonical_counter_name("ice age-2"));
        assert!(is_canonical_counter_name(&"a".repeat(40)));
        for invalid in [
            "",
            "Charge",
            " charge",
            "double  space",
            "double--dash",
            "back-",
            "é",
            "1counter",
        ] {
            assert!(!is_canonical_counter_name(invalid));
        }
        assert!(!is_canonical_counter_name(&"a".repeat(41)));
    }
}
