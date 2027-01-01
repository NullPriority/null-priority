pub fn quality_plan(
    quality: &str,
    battlefield: bool,
    phased_out: bool,
    previous: u64,
    current: u64,
    own_turn: bool,
) -> Result<(Option<&'static str>, u8), &'static str> {
    let (keyword, scry) = match quality {
        "haste" => ("Haste", 0),
        "indestructible_own_turn_scry" => ("Indestructible", if own_turn { 2 } else { 0 }),
        _ => return Err("Unknown return quality"),
    };
    let arrived = battlefield && !phased_out && previous.checked_add(1) == Some(current);
    Ok((arrived.then_some(keyword), scry))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn raise_kernel() {
        let plan = |zone, phased, counter, turn| {
            quality_plan(
                "indestructible_own_turn_scry",
                zone,
                phased,
                3,
                counter,
                turn,
            )
            .unwrap()
        };
        assert_eq!(plan(true, false, 4, false), (Some("Indestructible"), 0));
        assert_eq!(plan(false, false, 4, true), (None, 2));
        assert_eq!(plan(true, true, 4, true), (None, 2));
        assert_eq!(plan(true, false, 6, true), (None, 2));
        assert_eq!(
            quality_plan("haste", true, false, 0, 1, true).unwrap(),
            (Some("Haste"), 0)
        );
    }
}
