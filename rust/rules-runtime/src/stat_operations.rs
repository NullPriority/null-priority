//! Checked scalar layer-seven operations shared by the Python bridge and Rust rules.

pub type Stats = (Option<i64>, Option<i64>);

include!("generated_stat_operations.rs");

pub fn operation_code(name: &str) -> Option<u8> {
    STAT_OPERATIONS
        .iter()
        .find_map(|(known, code)| (*known == name).then_some(*code))
}

pub fn apply(
    operations: impl IntoIterator<Item = (u8, i64, i64)>,
    mut stats: Stats,
    creature: bool,
    mana_value: Option<i64>,
) -> Option<Stats> {
    for (opcode, power, toughness) in operations {
        stats = stat(opcode, stats, power, toughness, creature, mana_value)?;
    }
    Some(stats)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn optional_stats_and_operation_order_match_the_source_contract() {
        let operations = [
            (operation_code("modify_power_toughness").unwrap(), 1, 2),
            (operation_code("switch_power_toughness").unwrap(), 0, 0),
        ];
        assert_eq!(
            apply(operations, (None, Some(3)), true, None),
            Some((Some(5), None))
        );
        assert_eq!(
            apply(operations, (Some(i64::MAX), Some(3)), true, None),
            None
        );
    }
}
