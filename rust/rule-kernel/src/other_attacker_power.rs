pub fn native_other_attacker_power_body(body: &str) -> bool {
    body.split_whitespace().collect::<Vec<_>>().join(" ")
        .replace('’', "'").eq_ignore_ascii_case(
            "you may have other attacking creatures get +X/+X until end of turn, where X is this creature's power."
        )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn optional_other_attackers_only() {
        let body = "You may have other attacking creatures get +X/+X until end of turn, where X is this creature’s power.";
        assert!(native_other_attacker_power_body(body));
        for (old, new) in [
            ("other ", ""),
            ("attacking ", ""),
            ("You may have ", ""),
            ("power", "toughness"),
            ("end of turn", "end of combat"),
        ] {
            assert!(!native_other_attacker_power_body(&body.replace(old, new)));
        }
    }
}
