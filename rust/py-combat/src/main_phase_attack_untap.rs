//! Compile closed phase instructions without changing the scheduler receipts.

pub(crate) fn version(material: &str) -> Option<i64> {
    match material {
        "after this main phase, there are two additional combat phases. at the beginning of each combat this turn, untap all creatures that attacked this turn." => {
            Some(1)
        }
        "untap all creatures that attacked this turn. after this main phase, there is an additional combat phase followed by an additional main phase." => {
            Some(2)
        }
        "untap all creatures you control that attacked this turn. if it's your main phase, there is an additional combat phase after this phase, followed by an additional main phase." => {
            Some(3)
        }
        "if it's your main phase, there is an additional combat phase after this phase, followed by an additional main phase. when you next attack this turn, untap each creature you control."
        | "if it's your main phase, there is an additional combat phase after this phase followed by an additional main phase. when you next attack this turn, untap each creature you control." => {
            Some(4)
        }
        "untap each creature you control. if it's your main phase, there is an additional combat phase after this phase."
        | "untap all creatures you control. if it's your main phase, there is an additional combat phase after this phase." => {
            Some(5)
        }
        _ => None,
    }
}

const POSTCOMBAT_MAIN: &str = "postcombat_main";

pub(crate) fn phase_timeline_issue(
    main: &str,
    pending: &[String],
    active: Option<&str>,
    reached: bool,
) -> Option<&'static str> {
    let insertable = |phase: &str| matches!(phase, "combat" | "beginning" | POSTCOMBAT_MAIN);
    if !matches!(main, "precombat_main" | POSTCOMBAT_MAIN)
        || pending.iter().any(|phase| !insertable(phase))
        || active.is_some_and(|phase| !insertable(phase))
        || pending.is_empty() && active.is_none()
    {
        return Some("An inserted combat requires its original main-phase boundary and queue");
    }
    if main == "precombat_main"
        && !reached
        && (pending.iter().any(|phase| phase == "beginning")
            || active == Some("beginning")
            || active == Some(POSTCOMBAT_MAIN))
    {
        return Some("An inserted beginning phase needs a reached postcombat main phase");
    }
    if reached && (main == POSTCOMBAT_MAIN || active.is_none()) {
        return Some("A reached inserted main requires an active insertion after precombat main");
    }
    let mut previous = active;
    for phase in pending {
        if phase == POSTCOMBAT_MAIN && previous != Some("combat") {
            return Some("An inserted main must follow its inserted combat");
        }
        previous = Some(phase);
    }
    None
}

pub(crate) fn new_insertion_allowed(active: Option<&str>) -> bool {
    active.is_none() || active == Some(POSTCOMBAT_MAIN)
}

pub(crate) fn has_reached_main(reached: bool, original: &str, next: &str) -> bool {
    reached || original == "precombat_main" && next == POSTCOMBAT_MAIN
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn entry_result_requires_the_complete_main_and_next_attack_instruction() {
        let timeline = "if it's your main phase, there is an additional combat phase after this phase, followed by an additional main phase.";
        let recovery = "when you next attack this turn, untap each creature you control.";
        assert_eq!(version(&format!("{timeline} {recovery}")), Some(4));
        assert_eq!(version(timeline), None);
        assert_eq!(
            version(&format!("{timeline} {recovery} another combat follows.")),
            None
        );
    }
}
