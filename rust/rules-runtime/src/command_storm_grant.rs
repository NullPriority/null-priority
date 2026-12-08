//! One ordinary Storm instance from a scoped command spell grant.

pub(crate) fn command_storm_clause(normalized: &str) -> bool {
    normalized.strip_suffix('.').unwrap_or(normalized)
        == "instant and sorcery spells you cast have storm"
}

pub(crate) fn supported_spell_type(types: &[String]) -> bool {
    types
        .iter()
        .any(|kind| matches!(kind.as_str(), "instant" | "sorcery"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_grant_uses_the_exact_controller_spell_union() {
        assert!(command_storm_clause(
            "instant and sorcery spells you cast have storm."
        ));
        assert!(!command_storm_clause(
            "instant and sorcery spells each opponent casts have storm."
        ));
        assert!(supported_spell_type(&["instant".into()]));
        assert!(!supported_spell_type(&["artifact".into()]));
    }
}
