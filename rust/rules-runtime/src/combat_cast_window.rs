#[cfg(feature = "python")]
use pyo3::prelude::*;

#[cfg_attr(feature = "python", pyfunction)]
fn combat_cast_window(
    turn: &str,
    phase: &str,
    own_turn: bool,
    caster_present: bool,
    active_present: bool,
) -> bool {
    caster_present
        && phase == "combat"
        && match turn {
            "any" => true,
            "opponent" => !own_turn && active_present,
            _ => false,
        }
}

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("COMBAT_CAST_WINDOW_ABI", 1)?;
    module.add_function(wrap_pyfunction!(combat_cast_window, module)?)
}

#[test]
fn combat_kernel() {
    for own in [true, false] {
        assert!(combat_cast_window("any", "combat", own, true, true));
        assert_eq!(
            combat_cast_window("opponent", "combat", own, true, true),
            !own
        );
        for turn in ["any", "opponent"] {
            assert!(!combat_cast_window(
                turn,
                "postcombat_main",
                own,
                true,
                true
            ));
            assert!(!combat_cast_window(turn, "combat", own, false, true));
        }
    }
    assert!(!combat_cast_window(
        "opponent", "combat", false, true, false
    ));
    assert!(!combat_cast_window("unknown", "combat", false, true, true));
}
