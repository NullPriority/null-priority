//! Parse scoped class levels and fixed results of authenticated mana-origin casts.

pub(crate) const FIXED_DRAW_LOSS_TEMPLATE: &str = "treasure-paid-cast-fixed-draw-loss-v1";

#[derive(Debug, Eq, PartialEq)]
pub(crate) enum PaidCastResult {
    ClassDamage,
    DrawAndLoseLife(u64),
}

pub(crate) fn paid_cast_result(text: &str) -> Option<PaidCastResult> {
    let body = text.strip_prefix(
        "whenever you cast a spell, if mana from a treasure was spent to cast it, ",
    )?;
    if body == "this class deals damage equal to that spell's mana value to each opponent." {
        return Some(PaidCastResult::ClassDamage);
    }
    let tail = body
        .strip_prefix("you draw a card and ")
        .or_else(|| body.strip_prefix("draw a card and "))?;
    let quantity = tail
        .strip_prefix("you lose ")
        .or_else(|| tail.strip_prefix("lose "))?
        .strip_suffix(" life.")?;
    if quantity == "one" {
        return Some(PaidCastResult::DrawAndLoseLife(1));
    }
    if quantity.starts_with('0') || !quantity.bytes().all(|byte| byte.is_ascii_digit()) {
        return None;
    }
    quantity
        .parse::<u64>()
        .ok()
        .filter(|amount| *amount > 0 && *amount <= i64::MAX as u64)
        .map(PaidCastResult::DrawAndLoseLife)
}

pub(crate) struct ClassLevel<'a> {
    pub activation_row: usize,
    pub level: u8,
    pub mana: &'a str,
}

fn level_declaration(text: &str) -> Option<(&str, &str)> {
    let (cost, clause) = text.rsplit_once(':')?;
    let clause = clause.trim_start();
    let (keyword, number) = clause.split_at_checked(5)?;
    if !keyword.eq_ignore_ascii_case("level")
        || !number.chars().next().is_some_and(char::is_whitespace)
    {
        return None;
    }
    Some((cost, number.trim_start()))
}

fn closed_mana_price(mut cost: &str, is_decimal: impl Fn(&str) -> bool) -> bool {
    if cost.is_empty() {
        return false;
    }
    while !cost.is_empty() {
        let Some((symbol, remaining)) =
            cost.strip_prefix('{').and_then(|tail| tail.split_once('}'))
        else {
            return false;
        };
        let mut letters = symbol.chars();
        let valid = match (letters.next(), letters.as_str()) {
            (Some(value), "") => matches!(
                value.to_ascii_uppercase(),
                '0'..='9' | 'W' | 'U' | 'B' | 'R' | 'G' | 'C'
            ),
            (Some('1'..='9'), tail) => is_decimal(tail),
            _ => false,
        };
        if !valid {
            return false;
        }
        cost = remaining;
    }
    true
}

pub(crate) fn class_levels<'a>(
    lines: &'a [String],
    is_decimal: impl Fn(&str) -> bool + Copy,
) -> Option<[ClassLevel<'a>; 2]> {
    let mut levels = Vec::new();
    for (row, line) in lines.iter().enumerate() {
        let Some((cost, number)) = level_declaration(line) else {
            continue;
        };
        if !is_decimal(number.trim_end()) {
            continue;
        }
        let level = match number {
            "2" => 2,
            "3" => 3,
            _ => return None,
        };
        if !closed_mana_price(cost, is_decimal) {
            return None;
        }
        levels.push(ClassLevel {
            activation_row: row,
            level,
            mana: cost,
        });
    }
    let [second, third]: [ClassLevel<'_>; 2] = levels.try_into().ok()?;
    (second.level == 2
        && third.level == 3
        && second.activation_row > 1
        && third.activation_row > second.activation_row + 1
        && third.activation_row < lines.len() - 1)
        .then_some([second, third])
}

pub(crate) fn valid_paid_cast_occurrence(
    original_stack: &str,
    current_stack: &str,
    original_identity: &str,
    current_identity: &str,
    original_controller: &str,
    controller: &str,
    paid: bool,
    copied: bool,
) -> bool {
    original_stack == current_stack
        && original_identity == current_identity
        && paid
        && (controller == original_controller || copied)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn original_paid_result_has_a_fixed_closed_quantity() {
        let prefix = "whenever you cast a spell, if mana from a treasure was spent to cast it, ";
        assert_eq!(
            paid_cast_result(&format!("{prefix}draw a card and lose 3 life.")),
            Some(PaidCastResult::DrawAndLoseLife(3))
        );
        assert_eq!(
            paid_cast_result(&format!("{prefix}draw a card and lose 0 life.")),
            None
        );
        assert_eq!(
            paid_cast_result(&format!("{prefix}draw a card and gain 3 life.")),
            None
        );
        assert_eq!(
            paid_cast_result(&format!("{prefix}target player draws and loses 3 life.")),
            None
        );
    }

    #[test]
    fn class_structure_requires_distinct_ordered_level_children() {
        let source = [
            "",
            "child1",
            "{2}{u}: Level 2",
            "child2",
            "{3}{R}: Level 3",
            "child3",
        ]
        .map(str::to_owned);
        let is_decimal =
            |value: &str| !value.is_empty() && value.bytes().all(|byte| byte.is_ascii_digit());
        let [second, third] = class_levels(&source, is_decimal).unwrap();
        assert_eq!(
            (
                second.activation_row,
                second.mana,
                third.activation_row,
                third.mana
            ),
            (2, "{2}{u}", 4, "{3}{R}")
        );
        let sentinel = source.map(|text| text.replace("Level 3", "Level 4"));
        assert!(class_levels(&sentinel, is_decimal).is_none());
    }
}
