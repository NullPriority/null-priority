/// Check an announced split against the two printed mana types. Availability
/// belongs to named_counter_activation_x, before the cost is committed.
#[cfg_attr(feature = "python", pyo3::pyfunction)]
pub(crate) fn storage_split(colors: &str, x: u64, amounts: [u64; 6]) -> Option<[u64; 6]> {
    let [a, b] = *<&[u8; 2]>::try_from(colors.as_bytes()).ok()?;
    if a == b || !b"WUBRG".contains(&a) || !b"WUBRG".contains(&b) {
        return None;
    }
    let mut remaining = x;
    for (&color, amount) in b"WUBRGC".iter().zip(amounts) {
        if amount != 0 && color != a && color != b {
            return None;
        }
        remaining = remaining.checked_sub(amount)?;
    }
    (remaining == 0).then_some(amounts)
}

#[test]
fn storage_split_conserves_x() {
    for x in 0..64 {
        for first in 0..=x {
            let amounts = [0, first, x - first, 0, 0, 0];
            assert_eq!(storage_split("UB", x, amounts), Some(amounts));
            assert_eq!(storage_split("UB", x + 1, amounts), None);
        }
    }
    assert_eq!(storage_split("UB", 1, [1, 0, 0, 0, 0, 0]), None);
    assert_eq!(
        storage_split("UB", u64::MAX, [0, u64::MAX, 1, 0, 0, 0]),
        None
    );
}
