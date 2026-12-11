//! Printed fixed characteristic results and their correlated untap scopes.

pub(crate) const VERSION_FIELD: &str = "target_player_stat_untap_version";
pub(crate) const OPERATION: &str = "modify_all_matching_permanents_until_end_of_turn";
pub(crate) const TARGET_PLAYER_CAPABILITY: &str =
    "continuous.resolution.target_player_stats_then_untap";
pub(crate) const CONTROLLER_SUBTYPE_CAPABILITY: &str =
    "continuous.resolution.controller_subtype_stats_then_untap";
pub(crate) const CONTROLLER_CREATURE_CAPABILITY: &str =
    "continuous.resolution.controller_creature_stats_then_untap";
pub(crate) const TARGET_MECHANICS: [&str; 3] = [
    "cr-115-targets",
    "cr-611-continuous-effects",
    "tap-and-untap",
];
pub(crate) const CONTROLLER_MECHANICS: [&str; 3] = [
    "cr-611-continuous-effects",
    "tap-and-untap",
    "trigger-event-normalized-spell-cast",
];

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum Scope {
    TargetPlayer,
    ControllerSubtypes,
    ControllerCreatures,
}

impl Scope {
    pub(crate) fn read(value: i64) -> Option<Self> {
        match value {
            1 => Some(Self::TargetPlayer),
            2 => Some(Self::ControllerSubtypes),
            3 => Some(Self::ControllerCreatures),
            _ => None,
        }
    }

    pub(crate) fn version(self) -> i64 {
        match self {
            Self::TargetPlayer => 1,
            Self::ControllerSubtypes => 2,
            Self::ControllerCreatures => 3,
        }
    }

    pub(crate) fn role(self) -> &'static str {
        match self {
            Self::TargetPlayer => "$target.0",
            _ => "$controller",
        }
    }

    pub(crate) fn capability(self) -> &'static str {
        match self {
            Self::TargetPlayer => TARGET_PLAYER_CAPABILITY,
            Self::ControllerSubtypes => CONTROLLER_SUBTYPE_CAPABILITY,
            Self::ControllerCreatures => CONTROLLER_CREATURE_CAPABILITY,
        }
    }
}

const UNTIL_END: &str = " until end of turn";

pub(crate) struct Deltas<'a> {
    pub power: &'a str,
    pub toughness: &'a str,
}

fn is_fixed_signed(value: &str) -> bool {
    value.strip_prefix(['+', '-']).is_some_and(|digits| {
        !digits.is_empty() && digits.bytes().all(|value| value.is_ascii_digit())
    })
}

fn deltas(str_value: &str) -> Option<Deltas<'_>> {
    let (power, toughness) = str_value.split_once('/')?;
    (is_fixed_signed(power) && is_fixed_signed(toughness)).then_some(Deltas { power, toughness })
}

pub(crate) struct StatUntap<'a> {
    pub scope: Scope,
    pub subject: &'a str,
    pub deltas: Deltas<'a>,
}

pub(crate) fn stat_untap(normalized: &str) -> Option<StatUntap<'_>> {
    let lower = normalized.to_ascii_lowercase();
    let (scope, rest) =
        if let Some(rest) = lower.strip_suffix(" until end of turn. untap those creatures.") {
            (Scope::ControllerCreatures, rest)
        } else {
            (
                Scope::ControllerSubtypes,
                lower.strip_suffix(" until end of turn. untap them.")?,
            )
        };
    let (subject, amount) = rest.split_once(" get ")?;
    let deltas = deltas(amount)?;
    let (scope, matching) = match (scope, subject) {
        (Scope::ControllerCreatures, "creatures you control") => (scope, "creatures"),
        (Scope::ControllerCreatures, _) => return None,
        (_, "creatures target player controls") => (Scope::TargetPlayer, "creatures"),
        (_, value) => (
            Scope::ControllerSubtypes,
            value.strip_suffix(" you control")?,
        ),
    };
    // Only the subtype selector retains the source's original spelling.
    let subject = if scope == Scope::ControllerSubtypes {
        &normalized[..matching.len()]
    } else {
        "creatures"
    };
    let start = rest.len() - amount.len();
    Some(StatUntap {
        scope,
        subject,
        deltas: Deltas {
            power: &normalized[start..start + deltas.power.len()],
            toughness: &normalized[rest.len() - deltas.toughness.len()..rest.len()],
        },
    })
}

pub(crate) fn same_name_deltas(text: &str) -> Option<Deltas<'_>> {
    const PREFIX: &str =
        "target creature and all other creatures with the same name as that creature get ";
    let material = text.trim().strip_suffix('.')?;
    let lower = material.to_ascii_lowercase();
    if !lower.starts_with(PREFIX) || !lower.ends_with(UNTIL_END) {
        return None;
    }
    deltas(&material[PREFIX.len()..material.len() - UNTIL_END.len()])
}

fn without_trailing_reminder(text: &str) -> &str {
    let text = text.trim();
    if !text.ends_with(')') {
        return text;
    }
    let mut depth = 0;
    for (index, character) in text.char_indices().rev() {
        match character {
            ')' => {
                depth += 1;
                if depth > 2 {
                    return text;
                }
            }
            '(' => {
                depth -= 1;
                if depth == 0 {
                    return text[..index].trim_end();
                }
            }
            _ => {}
        }
    }
    text
}

pub(crate) fn until_body(original: &str) -> Option<&str> {
    let material = without_trailing_reminder(original);
    if material.contains('\n') {
        return None;
    }
    let lower = material.to_ascii_lowercase();
    if lower.starts_with("until end of turn, ") {
        return material
            .trim_end_matches('.')
            .get("until end of turn, ".len()..)
            .filter(|body| !body.is_empty());
    }
    let without_period = material.strip_suffix('.').unwrap_or(material);
    without_period
        .to_ascii_lowercase()
        .ends_with(UNTIL_END)
        .then(|| without_period[..without_period.len() - UNTIL_END.len()].trim_end_matches('.'))
        .filter(|body| !body.is_empty())
}

pub(crate) fn result_parts(text: &str) -> Option<(&str, bool, &str)> {
    if text.contains('\n') {
        return None;
    }
    let lower = text.to_ascii_lowercase();
    let (index, marker, stats) = [
        (" get ", true),
        (" gets ", true),
        (" gain ", false),
        (" gains ", false),
    ]
    .into_iter()
    .filter_map(|(marker, stats)| lower.find(marker).map(|index| (index, marker, stats)))
    .filter(|(index, marker, _)| *index != 0 && *index + marker.len() < text.len())
    .min_by_key(|(index, _, _)| *index)?;
    Some((&text[..index], stats, &text[index + marker.len()..]))
}

pub(crate) fn keyword_first(text: &str) -> Option<String> {
    let (subject, is_stats, body) = result_parts(until_body(text)?)?;
    if is_stats {
        return None;
    }
    let lower = body.to_ascii_lowercase();
    for fragment in [" and get ", " and gets "] {
        if let Some(index) = lower.rfind(fragment) {
            let amount = &body[index + fragment.len()..];
            if deltas(amount).is_some() && index != 0 {
                return Some(format!(
                    "{subject} get {amount} and gain {} until end of turn.",
                    &body[..index]
                ));
            }
        }
    }
    None
}

pub(crate) fn printed_combined_stats(text: &str) -> Option<String> {
    let marker = " and gains ";
    let index = text.to_ascii_lowercase().find(marker)?;
    let (stats, keywords) = (&text[..index], &text[index + marker.len()..]);
    (deltas(stats).is_some() && !keywords.is_empty())
        .then(|| format!("{stats} and gain {keywords}"))
}

pub(crate) fn excluded_creature_subtypes(normalized: &str) -> Option<Vec<&str>> {
    if let Some(subtype) = normalized
        .strip_prefix("each non-")
        .and_then(|body| body.strip_suffix(" creature"))
    {
        return Some(vec![subtype]);
    }
    let list = normalized
        .strip_prefix("each creature that isn't ")
        .or_else(|| normalized.strip_prefix("each creature that isn’t "))
        .or_else(|| normalized.strip_prefix("each creature that is not "))?;
    let list = list
        .strip_prefix("an ")
        .or_else(|| list.strip_prefix("a "))?;
    let (initial, final_subtype) = list.rsplit_once(" or ")?;
    let subtypes: Vec<_> = initial
        .trim_end_matches(',')
        .split(", ")
        .chain(std::iter::once(final_subtype))
        .collect();
    (2..=4).contains(&subtypes.len()).then_some(subtypes)
}

pub(crate) fn unowned_creature_subject(normalized: &str) -> Option<String> {
    let subject = normalized
        .strip_prefix("each ")?
        .strip_suffix(" you don't control")?;
    (!subject.is_empty()).then(|| format!("each {subject} your opponents control"))
}

pub(crate) fn numeric_subject(text: &str) -> Option<(&str, &'static str, bool, &str)> {
    let lower = text.to_ascii_lowercase();
    for (needle, stat) in [(" with power ", "power"), (" with toughness ", "toughness")] {
        if let Some(index) = lower.rfind(needle) {
            let tail = &lower[index + needle.len()..];
            let (amount, greater) = if let Some(amount) = tail.strip_suffix(" or greater") {
                (amount, true)
            } else if let Some(amount) = tail.strip_suffix(" or less") {
                (amount, false)
            } else {
                continue;
            };
            if index != 0 && !amount.is_empty() && amount.bytes().all(|n| n.is_ascii_digit()) {
                let start = index + needle.len();
                return Some((
                    &text[..index],
                    stat,
                    greater,
                    &text[start..start + amount.len()],
                ));
            }
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn controller_creatures_use_a_distinct_scope_from_the_incumbents() {
        let all =
            stat_untap("Creatures you control get +1/+1 until end of turn. Untap those creatures.")
                .unwrap();
        assert_eq!(all.scope, Scope::ControllerCreatures);
        assert_eq!(all.scope.version(), 3);
        assert_eq!(all.scope.role(), "$controller");
        assert_eq!((all.deltas.power, all.deltas.toughness), ("+1", "+1"));
        let subset =
            stat_untap("Birds or Bats you control get +2/+1 until end of turn. Untap them.")
                .unwrap();
        assert_eq!(
            (subset.scope, subset.subject),
            (Scope::ControllerSubtypes, "Birds or Bats")
        );
        let target =
            stat_untap("Creatures target player controls get +1/-2 until end of turn. Untap them.")
                .unwrap();
        assert_eq!(
            (target.scope, target.scope.role()),
            (Scope::TargetPlayer, "$target.0")
        );
    }

    #[test]
    fn wrong_recipients_duration_or_untap_relationship_are_rejected() {
        for text in [
            "Creatures your opponents control get +1/+1 until end of turn. Untap those creatures.",
            "Birds you control get +1/+1 until end of turn. Untap those creatures.",
            "Creatures you control get +1/+1 until your next turn. Untap those creatures.",
            "Creatures you control get +1/+1 until end of turn. Untap each artifact you control.",
        ] {
            assert!(stat_untap(text).is_none(), "{text}");
        }
    }

    #[test]
    fn original_public_set_composition_preserves_text_and_numeric_boundary() {
        assert_eq!(
            keyword_first("Until end of turn, Clerics gain vigilance and get +2/+1."),
            Some("Clerics get +2/+1 and gain vigilance until end of turn.".into()),
        );
        assert_eq!(
            numeric_subject("Creatures you control with Toughness 14 or less"),
            Some(("Creatures you control", "toughness", false, "14")),
        );
        assert_eq!(
            until_body("Clerics gain flying until end of turn. (An example.)"),
            Some("Clerics gain flying")
        );
    }
}
