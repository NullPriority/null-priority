/// Check an announced split against the printed mana colors (two-color pair or WUBRG).
/// Availability belongs to named_counter_activation_x, before the cost is committed.
#[cfg_attr(feature = "python", pyo3::pyfunction)]
pub(crate) fn storage_split(colors: &str, x: u64, amounts: [u64; 6]) -> Option<[u64; 6]> {
    let allowed: &[u8] = if colors == "WUBRG" {
        b"WUBRG"
    } else {
        let [a, b] = *<&[u8; 2]>::try_from(colors.as_bytes()).ok()?;
        if a == b || !b"WUBRG".contains(&a) || !b"WUBRG".contains(&b) {
            return None;
        }
        colors.as_bytes()
    };
    let mut remaining = x;
    for (&color, amount) in b"WUBRGC".iter().zip(amounts) {
        if amount != 0 && !allowed.contains(&color) {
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
    let five = [1, 2, 0, 1, 1, 0];
    assert_eq!(storage_split("WUBRG", 5, five), Some(five));
    assert_eq!(storage_split("WUBRG", 4, five), None);
    assert_eq!(storage_split("WUBRG", 1, [0, 0, 0, 0, 0, 1]), None);
    assert_eq!(storage_split("WUB", 1, [1, 0, 0, 0, 0, 0]), None);
}
