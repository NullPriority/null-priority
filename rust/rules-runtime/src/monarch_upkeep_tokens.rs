//! Pure gates for a current opposing public monarch designation.

pub(crate) fn matches_upkeep_condition(prefix: &str, condition: &str) -> bool {
    prefix == "at the beginning of your upkeep" && condition == "an opponent is the monarch"
}

pub(crate) fn opponent_is_monarch(
    controller: &str,
    monarch: Option<&str>,
    active: &[String],
) -> bool {
    let Some(holder) = monarch else {
        return false;
    };
    !controller.is_empty()
        && holder != controller
        && active.iter().any(|seat| seat == controller)
        && active.iter().any(|seat| seat == holder)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_opponent_holding_the_designation_is_distinct_from_its_absence() {
        let seats = ["A".into(), "B".into(), "C".into()];
        assert!(!opponent_is_monarch("A", None, &seats));
        assert!(!opponent_is_monarch("A", Some("A"), &seats));
        assert!(!opponent_is_monarch("A", Some("D"), &seats));
        assert!(opponent_is_monarch("A", Some("C"), &seats));
        assert!(matches_upkeep_condition(
            "at the beginning of your upkeep",
            "an opponent is the monarch"
        ));
        assert!(!matches_upkeep_condition(
            "at the beginning of your upkeep",
            "you aren't the monarch"
        ));
    }
}
