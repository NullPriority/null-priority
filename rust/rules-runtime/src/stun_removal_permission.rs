#[cfg(feature = "python")]
use pyo3::prelude::*;

const STUN: &str = "Stun counters can't be removed from permanents your opponents control.";
const REMINDER: &str = " (They won't untap if they have stun counters.)";

#[cfg_attr(feature = "python", pyfunction)]
fn matches_stun_removal_restriction(text: &str) -> bool {
    text.strip_suffix(REMINDER)
        .unwrap_or(text)
        .eq_ignore_ascii_case(STUN)
}

#[cfg_attr(feature = "python", pyfunction)]
fn stun_removal_prohibited(controller: &str, sources: Vec<String>) -> bool {
    sources.iter().any(|source| source != controller)
}

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(matches_stun_removal_restriction, module)?)?;
    module.add_function(wrap_pyfunction!(stun_removal_prohibited, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn current_opponent_only() {
        assert!(matches_stun_removal_restriction(&format!(
            "{STUN}{REMINDER}"
        )));
        assert!(!matches_stun_removal_restriction(
            &STUN.replace("your opponents", "you")
        ));
        assert!(!stun_removal_prohibited("A", vec!["A".into()]));
        assert!(stun_removal_prohibited("A", vec!["A".into(), "B".into()]));
        assert!(!stun_removal_prohibited("A", vec![]));
    }
}
