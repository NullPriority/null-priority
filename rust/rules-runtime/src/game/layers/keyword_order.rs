//! Resolve ordered, named layer-six edits over one known baseline.

use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::{Keyword, ManaColor};
use crate::game::wire::{Error, ErrorCode};

#[derive(Clone, Copy)]
pub(super) enum KeywordEdit<'a> {
    Grant(&'a [Keyword]),
    GrantOne(Keyword),
    Remove(&'a [Keyword]),
    RemoveDefensiveFamilies,
    RemoveAll,
}

#[derive(Clone, Copy)]
pub(super) struct StampedKeywordEdit<'a> {
    pub timestamp: u64,
    pub edit: KeywordEdit<'a>,
}

/// The caller supplies only effects already checked for this exact recipient.
/// The state timestamp orders separate effects. The supplied order breaks ties
/// between clauses of one effect, when that order has already been authorized.
pub(super) fn apply_keyword_edits(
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
        Keyword::Hexproof | Keyword::Shroud | Keyword::Indestructible => true,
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
        | Keyword::Banding => false,
    }
}

/// Text label predicate matching `c10_turn_history::native_defensive_keyword_survivors`.
pub fn is_defensive_keyword_label(label: &str) -> bool {
    let value = label.to_ascii_lowercase();
    value == "hexproof"
        || value.starts_with("hexproof from ")
        || value == "indestructible"
        || value == "shroud"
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
}
