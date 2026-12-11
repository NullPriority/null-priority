#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum Route<'a> {
    CounterDrawProliferate,
    TableDrawAttackRestriction,
    CastOpposingPlayersDraw,
    CastRecruit,
    DamageDealerDraw,
    DamageDealerLifeDraw,
    DefenderDrawCombatRemoval,
    DefenderOptionalDraw(&'a str),
}

pub(crate) struct Scope<'a> {
    pub event: &'a str,
    pub zone: &'a str,
    pub variant: &'a str,
    pub counter_combat_variant: &'a str,
    pub damage_dealer_variant: &'a str,
}

pub(crate) fn route<'a>(scope: Scope<'_>, normalized: &str, trimmed: &'a str) -> Option<Route<'a>> {
    let normalized = normalized.strip_suffix('.').unwrap_or(normalized);
    if scope.variant == scope.damage_dealer_variant {
        return match (scope.event, scope.zone, normalized) {
            ("damage.dealt", "battlefield", "its controller may draw a card") => {
                Some(Route::DamageDealerDraw)
            }
            (
                "damage.dealt",
                "battlefield",
                "its controller may pay 1 life. if they do, they draw a card",
            ) => Some(Route::DamageDealerLifeDraw),
            _ => None,
        };
    }
    match (scope.event, scope.zone, scope.variant, normalized) {
        ("damage.dealt", "battlefield", variant, "you may draw a card and proliferate")
            if variant == scope.counter_combat_variant =>
        {
            Some(Route::CounterDrawProliferate)
        }
        ("step.begin", "battlefield", "your end step", value)
            if table_attack_restriction(value) =>
        {
            Some(Route::TableDrawAttackRestriction)
        }
        ("spell.cast", "battlefield", _, "recruit" | "you recruit") => Some(Route::CastRecruit),
        (
            "spell.cast",
            "battlefield",
            _,
            "each of that player's opponents may draw a card"
            | "each of that player’s opponents may draw a card",
        ) => Some(Route::CastOpposingPlayersDraw),
        (
            "creature.attacks",
            _,
            "source_attacks",
            "defending player may have you draw a card. if they do, untap this creature and remove it from combat",
        ) => Some(Route::DefenderDrawCombatRemoval),
        ("creature.attacks", _, "source_attacks", _) => {
            const PREFIX: &str = "defending player may draw ";
            let (head, remainder) = trimmed.split_at_checked(PREFIX.len())?;
            (!remainder.is_empty()
                && !remainder.contains('\n')
                && head.eq_ignore_ascii_case(PREFIX))
            .then_some(Route::DefenderOptionalDraw(remainder))
        }
        _ => None,
    }
}

fn table_attack_restriction(text: &str) -> bool {
    let Some(tail) = text.strip_prefix("each player may draw a card. each opponent who does can")
    else {
        return false;
    };
    let tail = tail.strip_prefix('\'').or_else(|| tail.strip_prefix('’'));
    tail == Some("t attack you or permanents you control during their next turn")
}

pub(crate) fn tempting_token(text: &str) -> Option<&str> {
    let rest = remove_prefix(text, "tempting offer — ")
        .or_else(|| remove_prefix(text, "tempting offer - "))
        .unwrap_or(text);
    let (definition, rest) = remove_prefix(rest, "draw a card and create ")?.split_once(". ")?;
    let (opponent, rest) =
        remove_prefix(rest, "then each opponent may draw a card and create ")?.split_once(". ")?;
    let repeated = remove_prefix(
        rest,
        "for each opponent who does, you draw a card and you create ",
    )?
    .strip_suffix('.')?;
    let normalized = definition.to_lowercase();
    (!definition.is_empty()
        && !definition.contains('.')
        && normalized == opponent.to_lowercase()
        && normalized == repeated.to_lowercase())
    .then_some(definition)
}

pub(crate) fn tempting_announced_token(text: &str) -> Option<&str> {
    let rest = remove_prefix(text, "tempting offer — ")
        .or_else(|| remove_prefix(text, "tempting offer - "))
        .unwrap_or(text);
    let (definition, rest) = remove_prefix(rest, "create x ")?.split_once(". ")?;
    let (opponent, rest) = remove_prefix(rest, "each opponent may create x ")?.split_once(". ")?;
    let repeated =
        remove_prefix(rest, "for each opponent who does, create x ")?.strip_suffix('.')?;
    let normalized = definition.to_lowercase();
    (!definition.is_empty()
        && !definition.contains('.')
        && normalized == opponent.to_lowercase()
        && normalized == repeated.to_lowercase())
    .then_some(definition)
}

fn remove_prefix<'a>(text: &'a str, prefix: &str) -> Option<&'a str> {
    let (head, rest) = text.split_at_checked(prefix.len())?;
    head.eq_ignore_ascii_case(prefix).then_some(rest)
}

pub(crate) fn optional_draw_shape(
    op: &str,
    player: &str,
    drawer: &str,
    count_positive: bool,
    private: bool,
) -> bool {
    op == "offer_draw"
        && player == "$controller"
        && drawer == "$controller"
        && count_positive
        && private
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn draw_offer_requires_a_closed_controller_private_amount() {
        assert!(optional_draw_shape(
            "offer_draw",
            "$controller",
            "$controller",
            true,
            true
        ));
        assert!(!optional_draw_shape(
            "offer_draw",
            "$controller",
            "$target",
            true,
            true
        ));
        assert!(!optional_draw_shape(
            "offer_draw",
            "$controller",
            "$controller",
            true,
            false
        ));
    }

    #[test]
    fn tempting_offer_reuses_one_complete_definition() {
        let original = "Draw a card and create a green Map token. Then each opponent may draw a card and create a GREEN map token. For each opponent who does, you draw a card and you create a green Map token.";
        assert_eq!(tempting_token(original), Some("a green Map token"));
        assert_eq!(tempting_token(&original.replacen("GREEN", "blue", 1)), None);
    }

    #[test]
    fn optional_draw_case_keeps_original_quantity_text() {
        let scope = Scope {
            event: "creature.attacks",
            zone: "battlefield",
            variant: "source_attacks",
            counter_combat_variant: "counter",
            damage_dealer_variant: "dealer",
        };
        assert_eq!(
            route(
                scope,
                "defending player may draw two cards.",
                "DEFENDING PLAYER MAY DRAW Two Cards."
            ),
            Some(Route::DefenderOptionalDraw("Two Cards."))
        );
    }
}
