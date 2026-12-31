//! Portable Harness price shapes and the exact end-step Infinity blink clause.

const END_STEP_BLINK: &str = "∞ — At the beginning of your end step, exile up to one other target nonland permanent you control, then return that card to the battlefield under its owner's control.";

pub fn infinity_end_step_blink_matches(text: &str) -> bool {
    text.eq_ignore_ascii_case(END_STEP_BLINK)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn infinity_blink_keeps_the_end_step_optional_other_and_owner_scope() {
        assert!(infinity_end_step_blink_matches(END_STEP_BLINK));
        for altered in [
            END_STEP_BLINK.replace("end step", "upkeep"),
            END_STEP_BLINK.replace("up to one other target", "target"),
            END_STEP_BLINK.replace("its owner's control", "your control"),
        ] {
            assert!(!infinity_end_step_blink_matches(&altered));
        }
    }
}
