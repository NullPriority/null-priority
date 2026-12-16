//! Closed compiler-only grammar for the existing impulse access instructions.

pub(crate) const MECHANIC: &str = "fixed-impulse-access";
pub(crate) const END_OF_TURN: &str = "until_end_of_turn";
pub(crate) const END_OF_NEXT_TURN: &str = "until_end_of_next_turn";
pub(crate) const NEXT_END_STEP: &str = "until_next_end_step";

const GRAVEYARD_PRICE: &str = concat!(
    "exile the top three cards of your library. ",
    "until the end of your next turn, you may play those cards. ",
    "if this spell was cast from a graveyard, you may play cards this way ",
    "without paying their mana costs."
);

pub(crate) fn graveyard_price_impulse(normalized: &str) -> Option<(u8, &'static str)> {
    (normalized == GRAVEYARD_PRICE).then_some((3, END_OF_NEXT_TURN))
}

#[test]
fn conditional_impulse_origin_and_scope() {
    let parse = graveyard_price_impulse;
    assert_eq!(parse(GRAVEYARD_PRICE), Some((3, END_OF_NEXT_TURN)));
    assert_eq!(parse(&GRAVEYARD_PRICE.replace("three", "four")), None);
}

pub(crate) fn opponent_top_three_next_turn(normalized: &str) -> bool {
    normalized.eq_ignore_ascii_case(concat!(
        "Target opponent exiles the top three cards of their library. ",
        "Until the end of your next turn, you may play those cards. ",
        "If you cast a spell this way, mana of any type can be spent to cast it."
    ))
}

const SPAWN: &str = concat!(
    "exile the top three cards of your library. you may play those cards this turn. ",
    "at the beginning of the next end step, if any of those cards remain exiled, put them into your graveyard, ",
    "then create a 0/1 colorless eldrazi spawn creature token for each card put into your graveyard this way. ",
    "those tokens have \"sacrifice this token: add {c}.\"",
);
const UPKEEP_EXILE_TYPE_TOKENS: &str = concat!(
    "exile the top two cards of your library. you may play them this turn. ",
    "if you exiled a land card this way, create a 3/1 red dinosaur creature token. ",
    "if you exiled a nonland card this way, create a treasure token.",
);
const SHUFFLED_FREE_PLAY: &str = concat!(
    "shuffle your library, then exile the top card. until end of turn, ",
    "you may play that card without paying its mana cost.",
);

pub(crate) struct ImpulseTemplate<T> {
    pub count: T,
    pub duration: &'static str,
    pub spawn_settlement: bool,
}

fn fixed_number_word(word: &str) -> bool {
    matches!(
        word,
        "a" | "one"
            | "two"
            | "three"
            | "four"
            | "five"
            | "six"
            | "seven"
            | "eight"
            | "nine"
            | "ten"
    )
}

fn play_clause(play: &str) -> Option<(&str, &'static str, bool)> {
    if let Some((duration, reference)) = play.split_once(", you may play ") {
        let resolved = match duration {
            "until your next end step" => NEXT_END_STEP,
            "until the end of your next turn" | "until end of your next turn" => END_OF_NEXT_TURN,
            "until the end of this turn"
            | "until end of this turn"
            | "until the end of turn"
            | "until end of turn" => END_OF_TURN,
            _ => return None,
        };
        return Some((reference, resolved, false));
    }
    let instruction = play.strip_prefix("you may play ")?;
    for (suffix, duration, current_result_reference) in [
        (" this turn", END_OF_TURN, false),
        (" until the end of your next turn", END_OF_NEXT_TURN, true),
        (" until end of your next turn", END_OF_NEXT_TURN, false),
        (" until your next end step", NEXT_END_STEP, false),
    ] {
        if let Some(reference) = instruction.strip_suffix(suffix) {
            return Some((reference, duration, current_result_reference));
        }
    }
    None
}

pub(crate) fn parse<T, E>(
    normalized: &str,
    one: T,
    three: T,
    literal: impl FnOnce(&str) -> Result<Option<T>, E>,
    is_one: impl Fn(&T) -> bool,
    is_plural: impl Fn(&T) -> bool,
) -> Result<Option<ImpulseTemplate<T>>, E> {
    if normalized == SPAWN {
        return Ok(Some(ImpulseTemplate {
            count: three,
            duration: END_OF_TURN,
            spawn_settlement: true,
        }));
    }
    let Some((quantity, play)) = normalized
        .strip_prefix("exile the top ")
        .and_then(|tail| tail.split_once(" of your library. "))
    else {
        return Ok(None);
    };
    let Some((reference, duration, current_result_reference)) =
        play_clause(play.strip_suffix('.').unwrap_or(play))
    else {
        return Ok(None);
    };
    if !matches!(reference, "that card" | "those cards" | "it" | "them")
        && !(current_result_reference && reference == "cards exiled this way")
    {
        return Ok(None);
    }
    // The adapter owns the existing fixed vocabulary and decimal conversion, including
    // Python's Unicode decimal syntax. No cast-X or dynamic quantity enters this family.
    let count = if quantity == "card" {
        one
    } else if let Some(numeric) = quantity.strip_suffix(" cards") {
        let Some(count) = literal(numeric)? else {
            return Ok(None);
        };
        count
    } else {
        return Ok(None);
    };
    let valid = if reference == "cards exiled this way" {
        is_plural(&count)
    } else {
        is_one(&count) == matches!(reference, "that card" | "it")
    };
    Ok(valid.then_some(ImpulseTemplate {
        count,
        duration,
        spawn_settlement: false,
    }))
}

pub(crate) fn quantity_is_word(value: &str) -> bool {
    fixed_number_word(value)
}

pub(crate) fn template_id(duration: &str, spawn_settlement: bool) -> &'static str {
    if spawn_settlement {
        return "fixed-impulse-spawn-settlement-v13";
    }
    match duration {
        END_OF_NEXT_TURN => "fixed-impulse-access-next-turn-v1",
        NEXT_END_STEP => "fixed-impulse-access-next-end-step-v1",
        _ => "fixed-impulse-access-turn-v1",
    }
}

pub(crate) fn upkeep_exile_type_tokens(event: &str, variant: &str, normalized: &str) -> bool {
    event == "step.begin" && variant == "your upkeep" && normalized == UPKEEP_EXILE_TYPE_TOKENS
}

pub(crate) fn shuffled_top_free_play(normalized: &str) -> bool {
    normalized == SHUFFLED_FREE_PLAY
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::convert::Infallible;

    fn numeric(value: &str) -> Result<Option<i64>, Infallible> {
        Ok(match value {
            "one" => Some(1),
            "two" => Some(2),
            "three" => Some(3),
            "five" => Some(5),
            _ => value.parse().ok(),
        })
    }

    fn parse_printed(text: &str) -> Option<ImpulseTemplate<i64>> {
        parse(
            text,
            1,
            3,
            numeric,
            |value| *value == 1,
            |value| *value >= 2,
        )
        .unwrap()
    }

    #[test]
    fn current_result_reference_preserves_fixed_count_and_next_turn() {
        let result = parse_printed(
            "exile the top two cards of your library. you may play cards exiled this way until the end of your next turn.",
        ).unwrap();
        assert_eq!(result.count, 2);
        assert_eq!(result.duration, END_OF_NEXT_TURN);
        assert!(!result.spawn_settlement);
    }

    #[test]
    fn current_result_reference_does_not_accept_adjacent_scopes() {
        for text in [
            "exile the top card of your library. you may play cards exiled this way until the end of your next turn.",
            "exile the top two cards of target player's library. you may play cards exiled this way until the end of your next turn.",
            "exile the top two cards of your library. you may play cards exiled this way this turn.",
            "exile the top two cards of your library. you may cast cards exiled this way until the end of your next turn.",
            "exile the top two cards of your library. you may play cards exiled this way without paying their mana costs.",
        ] {
            assert!(parse_printed(text).is_none(), "{text}");
        }
    }

    #[test]
    fn legacy_reference_forms_continue_to_select_the_original_durations() {
        for (text, count, duration) in [
            (
                "exile the top card of your library. until end of turn, you may play it.",
                1,
                END_OF_TURN,
            ),
            (
                "exile the top two cards of your library. you may play them until end of your next turn.",
                2,
                END_OF_NEXT_TURN,
            ),
            (
                "exile the top two cards of your library. until your next end step, you may play those cards.",
                2,
                NEXT_END_STEP,
            ),
        ] {
            let parsed = parse_printed(text).unwrap();
            assert_eq!((parsed.count, parsed.duration), (count, duration));
        }
        assert!(parse_printed(SPAWN).unwrap().spawn_settlement);
    }
}
