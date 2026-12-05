//! Closed delayed-object scopes over already committed game facts.

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum DeathScope {
    SourceHand,
    OtherHand,
    OtherMulticolorHand,
    ControlledBattlefield,
}

impl DeathScope {
    pub(crate) fn read(mode: &str) -> Option<Self> {
        match mode {
            "source-hand" => Some(Self::SourceHand),
            "other-hand" => Some(Self::OtherHand),
            "other-multicolor-hand" => Some(Self::OtherMulticolorHand),
            "controlled-battlefield" => Some(Self::ControlledBattlefield),
            _ => None,
        }
    }

    pub(crate) fn event(self) -> &'static str {
        match self {
            Self::SourceHand => "permanent.graveyard.self",
            _ => "permanent.graveyard",
        }
    }
}

pub(crate) fn death_scope(
    controlled: bool,
    other: bool,
    self_hand: bool,
    multicolor: bool,
) -> Option<DeathScope> {
    if multicolor && (controlled || other) || controlled && other {
        return None;
    }
    if controlled {
        Some(DeathScope::ControlledBattlefield)
    } else if other {
        Some(DeathScope::OtherHand)
    } else if multicolor {
        Some(DeathScope::OtherMulticolorHand)
    } else {
        self_hand.then_some(DeathScope::SourceHand)
    }
}

#[derive(Clone, Copy)]
pub(crate) struct DeathOccurrence<'a> {
    pub source: &'a str,
    pub death: &'a str,
    pub observer: Option<&'a str>,
    pub resolver: &'a str,
    pub previous_controller: Option<&'a str>,
    pub copied: bool,
    pub nontoken: bool,
    pub multicolored: bool,
    pub creature: bool,
}

pub(crate) fn death_role(scope: DeathScope, facts: DeathOccurrence<'_>) -> bool {
    if facts.source.is_empty() || facts.death.is_empty() {
        return false;
    }
    let same = facts.source == facts.death;
    match scope {
        DeathScope::SourceHand => same,
        DeathScope::ControlledBattlefield
        | DeathScope::OtherHand
        | DeathScope::OtherMulticolorHand => {
            let Some(observer) = facts.observer.filter(|text| !text.is_empty()) else {
                return false;
            };
            if observer != facts.resolver && !facts.copied {
                return false;
            }
            if same {
                return scope == DeathScope::ControlledBattlefield;
            }
            let qualified = if scope == DeathScope::OtherMulticolorHand {
                facts.multicolored
            } else {
                facts.nontoken
            };
            facts.previous_controller == Some(observer) && qualified && facts.creature
        }
    }
}

pub(crate) fn cut_prefix<'a>(text: &'a str, prefix: &str) -> Option<&'a str> {
    let (head, rest) = text.split_at_checked(prefix.len())?;
    head.eq_ignore_ascii_case(prefix).then_some(rest)
}

pub(crate) fn cut_suffix<'a>(text: &'a str, suffix: &str) -> Option<&'a str> {
    let split = text.len().checked_sub(suffix.len())?;
    let (rest, tail) = text.split_at_checked(split)?;
    tail.eq_ignore_ascii_case(suffix).then_some(rest)
}

fn owner_hand<'a>(body: &'a str, ending: &str, curly: bool) -> Option<&'a str> {
    let rest = cut_suffix(body, ending)?;
    cut_suffix(rest, " to its owner's hand").or_else(|| {
        curly
            .then(|| cut_suffix(rest, " to its owner’s hand"))
            .flatten()
    })
}

pub(crate) fn paid_owner_hand(text: &str) -> Option<&str> {
    let body = cut_prefix(text, "return ")?;
    owner_hand(body, " at the beginning of the next end step.", true)
        .filter(|subject| !subject.is_empty())
}

pub(crate) fn death_activation(text: &str, sacrifice: bool) -> Option<bool> {
    if sacrifice && text.eq_ignore_ascii_case(
        "when target creature is put into your graveyard this turn, return that card to the battlefield.") {
        return Some(true);
    }
    let body = cut_prefix(
        text,
        "choose target creature with a counter on it. when that creature dies this turn, ",
    )?;
    owner_hand(body, ".", true)
        .filter(|action| action.eq_ignore_ascii_case("return that card"))
        .map(|_| false)
}

pub(crate) fn delayed_death_node(text: &str) -> Option<(&'static str, &str)> {
    let tail = cut_prefix(text, "when ").or_else(|| cut_prefix(text, "whenever "))?;
    for apostrophe in ["'", "’"] {
        let suffix = format!(
            "another nontoken creature you control dies, return that card to its owner{apostrophe}s hand at the beginning of the next end step."
        );
        if tail.eq_ignore_ascii_case(&suffix) {
            return Some(("other-hand", ""));
        }
        let suffix = format!(
            "another multicolored creature you control dies, return it to its owner{apostrophe}s hand at the beginning of the next end step."
        );
        if tail.eq_ignore_ascii_case(&suffix) {
            return Some(("other-multicolor-hand", ""));
        }
    }
    let subject = cut_suffix(
        tail,
        " or another nontoken creature you control dies, return that card to the battlefield under your control at the beginning of the next end step.",
    )?;
    (!subject.is_empty() && !subject.contains('\n')).then_some(("controlled-battlefield", subject))
}

pub(crate) fn timing(body: &str) -> Option<(&str, &'static str)> {
    [
        (" at end of combat.", "end_of_combat"),
        (" at the beginning of the next end step.", "next_end_step"),
    ]
    .into_iter()
    .find_map(|(suffix, value)| cut_suffix(body, suffix).map(|rest| (rest, value)))
}

pub(crate) fn object_action(body: &str) -> Option<(&'static str, &str, &'static str)> {
    let (verb_subject, when) = timing(body).or_else(|| {
        timing(cut_suffix(
            body,
            " (return it only if it's on the battlefield.)",
        )?)
        .filter(|(prefix, _)| cut_prefix(prefix, "return ").is_some())
    })?;
    let (action, subject) = ["destroy", "sacrifice"]
        .into_iter()
        .find_map(|verb| {
            cut_prefix(
                verb_subject,
                if verb == "destroy" {
                    "destroy "
                } else {
                    "sacrifice "
                },
            )
            .map(|subject| (verb, subject))
        })
        .or_else(|| {
            owner_hand(cut_prefix(verb_subject, "return ")?, "", false)
                .map(|subject| ("bounce", subject))
        })?;
    (!subject.is_empty() && !subject.contains('\n')).then_some((action, subject, when))
}

pub(crate) fn object_reference(
    subject: &str,
    variant: &str,
    event: &str,
    named_source: bool,
    damage_variant: &str,
) -> Option<&'static str> {
    let subject = subject.to_lowercase();
    if subject == "that creature" {
        if variant == "source_block_pair_counterpart" {
            return Some("event-block-counterpart");
        }
        if variant == damage_variant {
            return Some("damage-recipient");
        }
    }
    (matches!(
        subject.as_str(),
        "this creature" | "this permanent" | "this artifact" | "this enchantment" | "this land"
    ) || named_source
        || matches!(subject.as_str(), "it" | "him" | "her")
            && allows_source_pronoun(event, variant))
    .then_some("source")
}

pub(crate) fn allows_source_pronoun(event: &str, variant: &str) -> bool {
    event.ends_with(".self")
        || matches!(
            variant,
            "source_attacks"
                | "this_creature_blocks"
                | "this_creature_becomes_blocked"
                | "source_attacks_or_blocks"
                | "source_blocks_or_becomes_blocked"
        )
}

pub(crate) fn counter_text(
    body: &str,
    event: &str,
    variant: &str,
) -> Option<(String, &'static str)> {
    let (body, when) = timing(body)?;
    if !(cut_prefix(body, "put ").is_some() || cut_prefix(body, "remove ").is_some())
        || body.contains('\n')
    {
        return None;
    }
    if allows_source_pronoun(event, variant) {
        for tail in [
            "on it", "on him", "on her", "from it", "from him", "from her",
        ] {
            if let Some(before) = cut_suffix(body, tail) {
                if before
                    .chars()
                    .next_back()
                    .is_none_or(|previous| !(previous.is_alphanumeric() || previous == '_'))
                {
                    let preposition = body[before.len()..].split_once(' ')?.0;
                    return Some((format!("{before}{preposition} this permanent."), when));
                }
            }
        }
    }
    Some((format!("{body}."), when))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn other_death_keeps_distinct_ownership_and_control_roles() {
        let mut facts = DeathOccurrence {
            source: "a@1",
            death: "b@2",
            observer: Some("B"),
            resolver: "B",
            previous_controller: Some("B"),
            copied: false,
            nontoken: true,
            multicolored: false,
            creature: true,
        };
        assert!(death_role(DeathScope::OtherHand, facts));
        facts.death = facts.source;
        assert!(!death_role(DeathScope::OtherHand, facts));
        assert!(death_role(DeathScope::ControlledBattlefield, facts));
        facts.death = "b@2";
        facts.previous_controller = Some("C");
        assert!(!death_role(DeathScope::OtherHand, facts));
        facts.previous_controller = Some("B");
        facts.nontoken = false;
        facts.multicolored = true;
        assert!(death_role(DeathScope::OtherMulticolorHand, facts));
        assert!(!death_role(DeathScope::OtherHand, facts));
    }

    #[test]
    fn quoted_sources_and_exact_timings_remain_intact() {
        assert_eq!(
            paid_owner_hand(
                "Return Veranda Protector to its owner’s hand at the beginning of the next end step."
            ),
            Some("Veranda Protector")
        );
        assert_eq!(
            object_action("Destroy that creature at end of combat."),
            Some(("destroy", "that creature", "end_of_combat"))
        );
        assert_eq!(
            object_action(
                "Destroy that creature at end of combat. (Return it only if it's on the battlefield.)"
            ),
            None
        );
        assert_eq!(
            counter_text(
                "Put two ward counters on it at end of combat.",
                "damage.dealt.self",
                "local"
            ),
            Some((
                "Put two ward counters on this permanent.".into(),
                "end_of_combat"
            ))
        );
    }
}
