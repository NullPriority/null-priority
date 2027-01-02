//! Resolve ordered, named layer-six edits over one known baseline.

use np_rules_state_data::artifacts::protection::ProtectionQuality;
use np_rules_state_data::artifacts::{Keyword, ManaColor};
use np_rules_state_data::wire::{Error, ErrorCode};

#[derive(Clone, Copy)]
pub enum KeywordEdit<'a> {
    Grant(&'a [Keyword]),
    GrantOne(Keyword),
    Remove(&'a [Keyword]),
    RemoveDefensiveFamilies,
    RemoveAll,
}

#[derive(Clone, Copy)]
pub struct StampedKeywordEdit<'a> {
    pub timestamp: u64,
    pub edit: KeywordEdit<'a>,
}

/// The caller supplies only effects already checked for this exact recipient.
/// The state timestamp orders separate effects. The supplied order breaks ties
/// between clauses of one effect, when that order has already been authorized.
pub fn apply_keyword_edits(
    keywords: &mut Vec<Keyword>,
    changes: &mut [StampedKeywordEdit<'_>],
) {
    changes.sort_by_key(|change| change.timestamp);
    for change in changes {
        match change.edit {
            KeywordEdit::Grant(added) => grant_keywords(keywords, added),
            KeywordEdit::GrantOne(keyword) => grant_keywords(keywords, &[keyword]),
            KeywordEdit::Remove(removed) => keywords.retain(|keyword| !removed.contains(keyword)),
            KeywordEdit::RemoveDefensiveFamilies => {
                keywords.retain(|keyword| !is_defensive_keyword(*keyword));
            }
            KeywordEdit::RemoveAll => keywords.clear(),
        }
    }
}

pub(super) fn grant_keywords(keywords: &mut Vec<Keyword>, added: &[Keyword]) {
    for &keyword in added {
        if !keywords.contains(&keyword) {
            keywords.push(keyword);
        }
    }
}

/// Typed defensive keywords covered by `remove_defensive_keyword_families`.
pub const fn is_defensive_keyword(keyword: Keyword) -> bool {
    match keyword {
        Keyword::Hexproof
        | Keyword::Shroud
        | Keyword::Indestructible
        | Keyword::Protection
        | Keyword::Ward => true,
        Keyword::Flying
        | Keyword::Reach
        | Keyword::Vigilance
        | Keyword::Haste
        | Keyword::Defender
        | Keyword::FirstStrike
        | Keyword::DoubleStrike
        | Keyword::Trample
        | Keyword::Deathtouch
        | Keyword::Lifelink
        | Keyword::Menace
        | Keyword::Phasing
        | Keyword::Banding
        | Keyword::Annihilator
        | Keyword::BattleCry
        | Keyword::Cascade
        | Keyword::Changeling
        | Keyword::Convoke
        | Keyword::Decayed
        | Keyword::Delve
        | Keyword::Dethrone
        | Keyword::Devoid
        | Keyword::Exalted
        | Keyword::Extort
        | Keyword::Fear
        | Keyword::Flanking
        | Keyword::Flash
        | Keyword::Forestwalk
        | Keyword::Horsemanship
        | Keyword::Infect
        | Keyword::Intimidate
        | Keyword::Islandwalk
        | Keyword::ArtifactLandwalk
        | Keyword::LegendaryLandwalk
        | Keyword::Desertwalk
        | Keyword::NonbasicLandwalk
        | Keyword::SnowForestwalk
        | Keyword::SnowLandwalk
        | Keyword::SnowSwampwalk
        | Keyword::Melee
        | Keyword::Modular
        | Keyword::Mountainwalk
        | Keyword::Myriad
        | Keyword::Persist
        | Keyword::Plainswalk
        | Keyword::Prowess
        | Keyword::Rebound
        | Keyword::Riot
        | Keyword::Shadow
        | Keyword::Skulk
        | Keyword::SplitSecond
        | Keyword::Storm
        | Keyword::Sunburst
        | Keyword::Swampwalk
        | Keyword::Toxic
        | Keyword::Training
        | Keyword::Undying
        | Keyword::Wither => false,
    }
}

/// Resolve a trimmed keyword label using `Keyword::label()` (case-insensitive).
pub fn keyword_from_label(label: &str) -> Option<Keyword> {
    let trimmed = label.trim();
    const ALL_KEYWORDS: [Keyword; 63] = [
        Keyword::Flying,
        Keyword::Reach,
        Keyword::Vigilance,
        Keyword::Haste,
        Keyword::Defender,
        Keyword::FirstStrike,
        Keyword::DoubleStrike,
        Keyword::Trample,
        Keyword::Deathtouch,
        Keyword::Lifelink,
        Keyword::Menace,
        Keyword::Hexproof,
        Keyword::Shroud,
        Keyword::Indestructible,
        Keyword::Phasing,
        Keyword::Banding,
        Keyword::Annihilator,
        Keyword::BattleCry,
        Keyword::Cascade,
        Keyword::Changeling,
        Keyword::Convoke,
        Keyword::Decayed,
        Keyword::Delve,
        Keyword::Dethrone,
        Keyword::Devoid,
        Keyword::Exalted,
        Keyword::Extort,
        Keyword::Fear,
        Keyword::Flanking,
        Keyword::Flash,
        Keyword::Forestwalk,
        Keyword::Horsemanship,
        Keyword::Infect,
        Keyword::Intimidate,
        Keyword::Islandwalk,
        Keyword::ArtifactLandwalk,
        Keyword::LegendaryLandwalk,
        Keyword::Desertwalk,
        Keyword::NonbasicLandwalk,
        Keyword::SnowForestwalk,
        Keyword::SnowLandwalk,
        Keyword::SnowSwampwalk,
        Keyword::Melee,
        Keyword::Modular,
        Keyword::Mountainwalk,
        Keyword::Myriad,
        Keyword::Persist,
        Keyword::Plainswalk,
        Keyword::Protection,
        Keyword::Prowess,
        Keyword::Rebound,
        Keyword::Riot,
        Keyword::Shadow,
        Keyword::Skulk,
        Keyword::SplitSecond,
        Keyword::Storm,
        Keyword::Sunburst,
        Keyword::Swampwalk,
        Keyword::Toxic,
        Keyword::Training,
        Keyword::Undying,
        Keyword::Ward,
        Keyword::Wither,
    ];
    ALL_KEYWORDS
        .into_iter()
        .find(|keyword| keyword.label().eq_ignore_ascii_case(trimmed))
}

/// Format typed keywords via the canonical `Keyword::label()`.
pub fn format_keyword_labels(keywords: &[Keyword]) -> Vec<&'static str> {
    keywords.iter().copied().map(Keyword::label).collect()
}

/// Text label predicate matching `c10_turn_history::native_defensive_keyword_survivors`.
pub fn is_defensive_keyword_label(label: &str) -> bool {
    let value = label.trim().to_ascii_lowercase();
    if keyword_from_label(&value).is_some_and(is_defensive_keyword) {
        return true;
    }
    value.starts_with("hexproof from ")
        || value == "protection"
        || value.starts_with("protection from ")
        || value == "ward"
        || value.starts_with("ward ")
        || value.starts_with("ward\u{2014}")
}

/// Layer 6 `remove_defensive_keyword_families` on typed characteristic vectors.
pub fn remove_defensive_keyword_families(
    keywords: &mut Vec<Keyword>,
    protection: &mut Vec<ProtectionQuality>,
    hexproof_from: &mut Vec<ManaColor>,
) {
    keywords.retain(|keyword| !is_defensive_keyword(*keyword));
    protection.clear();
    hexproof_from.clear();
}

/// Layer 6 `remove_defensive_keyword_families` on textual ability labels.
pub fn remove_defensive_ability_labels(labels: &mut Vec<String>) {
    labels.retain(|label| !is_defensive_keyword_label(label));
}

/// Layer 6 `remove_color_protection`: rejects colorless and strips the exact color quality.
pub fn remove_color_protection(
    protection: &mut Vec<ProtectionQuality>,
    color: ManaColor,
) -> Result<(), Error> {
    if color == ManaColor::Colorless {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "remove_color_protection requires an actual color",
        ));
    }
    protection.retain(|quality| *quality != ProtectionQuality::Color(color));
    Ok(())
}

/// Layer 6 `add_rules_text`: appends a distinct trimmed rules line.
pub fn add_rules_text_line(text: &mut String, line: &str) -> Result<(), Error> {
    let trimmed = line.trim();
    if trimmed.is_empty() {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "add_rules_text requires a non-empty rules line",
        ));
    }
    if text.lines().any(|existing| existing.trim() == trimmed) {
        return Ok(());
    }
    let current = text.trim();
    if current.is_empty() {
        *text = trimmed.to_owned();
    } else {
        *text = format!("{current}\n{trimmed}");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn named_loss_applies_between_older_and_later_grants() {
        let earlier = [Keyword::Indestructible];
        let loss = [Keyword::Hexproof, Keyword::Indestructible];
        let later = [Keyword::Hexproof];
        let mut baseline = vec![Keyword::Hexproof, Keyword::Lifelink];
        let mut effects = [
            StampedKeywordEdit {
                timestamp: 13,
                edit: KeywordEdit::Grant(&later),
            },
            StampedKeywordEdit {
                timestamp: 8,
                edit: KeywordEdit::Grant(&earlier),
            },
            StampedKeywordEdit {
                timestamp: 12,
                edit: KeywordEdit::Remove(&loss),
            },
        ];
        apply_keyword_edits(&mut baseline, &mut effects);
        assert_eq!(baseline, [Keyword::Lifelink, Keyword::Hexproof]);
    }

    #[test]
    fn keyword_labels_round_trip_and_defensive_family_removal_preserves_order() {
        for keyword in [
            Keyword::Flying,
            Keyword::Reach,
            Keyword::Vigilance,
            Keyword::Haste,
            Keyword::Defender,
            Keyword::FirstStrike,
            Keyword::DoubleStrike,
            Keyword::Trample,
            Keyword::Deathtouch,
            Keyword::Lifelink,
            Keyword::Menace,
            Keyword::Hexproof,
            Keyword::Shroud,
            Keyword::Indestructible,
            Keyword::Phasing,
            Keyword::Banding,
            Keyword::Annihilator,
            Keyword::BattleCry,
            Keyword::Cascade,
            Keyword::Changeling,
            Keyword::Convoke,
            Keyword::Decayed,
            Keyword::Delve,
            Keyword::Dethrone,
            Keyword::Devoid,
            Keyword::Exalted,
            Keyword::Extort,
            Keyword::Fear,
            Keyword::Flanking,
            Keyword::Flash,
            Keyword::Forestwalk,
            Keyword::Horsemanship,
            Keyword::Infect,
            Keyword::Intimidate,
            Keyword::Islandwalk,
            Keyword::ArtifactLandwalk,
            Keyword::LegendaryLandwalk,
            Keyword::Desertwalk,
            Keyword::NonbasicLandwalk,
            Keyword::SnowForestwalk,
            Keyword::SnowLandwalk,
            Keyword::SnowSwampwalk,
            Keyword::Melee,
            Keyword::Modular,
            Keyword::Mountainwalk,
            Keyword::Myriad,
            Keyword::Persist,
            Keyword::Plainswalk,
            Keyword::Protection,
            Keyword::Prowess,
            Keyword::Rebound,
            Keyword::Riot,
            Keyword::Shadow,
            Keyword::Skulk,
            Keyword::SplitSecond,
            Keyword::Storm,
            Keyword::Sunburst,
            Keyword::Swampwalk,
            Keyword::Toxic,
            Keyword::Training,
            Keyword::Undying,
            Keyword::Ward,
            Keyword::Wither,
        ] {
            assert_eq!(keyword_from_label(keyword.label()), Some(keyword));
            assert_eq!(
                is_defensive_keyword_label(keyword.label()),
                is_defensive_keyword(keyword)
            );
        }
        assert!(is_defensive_keyword_label("Hexproof from red"));
        assert!(is_defensive_keyword_label("Protection from black"));
        assert!(is_defensive_keyword_label("Ward {2}"));
        assert!(is_defensive_keyword_label("Ward\u{2014}Discard a card"));
        assert!(!is_defensive_keyword_label("First strike"));
        assert_eq!(
            format_keyword_labels(&[Keyword::FirstStrike, Keyword::Flying]),
            vec!["First strike", "Flying"]
        );

        let mut keywords = vec![Keyword::Flying, Keyword::Hexproof, Keyword::Shroud];
        let mut edits = [
            StampedKeywordEdit {
                timestamp: 10,
                edit: KeywordEdit::RemoveDefensiveFamilies,
            },
            StampedKeywordEdit {
                timestamp: 10,
                edit: KeywordEdit::GrantOne(Keyword::Indestructible),
            },
        ];
        // Equal timestamp preserves supplied intra-effect clause order.
        apply_keyword_edits(&mut keywords, &mut edits);
        assert_eq!(keywords, [Keyword::Flying, Keyword::Indestructible]);
    }
}
