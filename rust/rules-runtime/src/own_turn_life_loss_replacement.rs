//! Scoped amount-only life loss rules and canonical commuting price receipts.

pub(crate) fn loss_double_clause(text: &str) -> bool {
    matches!(
        text.strip_suffix('.').unwrap_or(text),
        "if an opponent would lose life during your turn, they lose twice that much life instead"
            | "if an opponent would lose life during your turn, that player loses twice that much life instead"
    )
}

pub(crate) fn applies_during_active_controller(controller: &str, active: Option<&str>) -> bool {
    !controller.is_empty() && active == Some(controller)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ordinary_life_loss_stays_distinct_from_damage_and_other_turns() {
        let text = "if an opponent would lose life during your turn, they lose twice that much life instead.";
        assert!(loss_double_clause(text));
        assert!(!loss_double_clause(
            &text.replace("lose life", "be dealt damage")
        ));
        assert!(!loss_double_clause(
            &text.replace("your turn", "their turn")
        ));
        assert!(applies_during_active_controller("A", Some("A")));
        assert!(!applies_during_active_controller("B", Some("A")));
        assert!(!applies_during_active_controller("B", None));
    }
}
