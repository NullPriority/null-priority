//! Resolve ordered, named layer-six edits over one known baseline.

use crate::game::artifacts::Keyword;

#[derive(Clone, Copy)]
pub(super) enum KeywordEdit<'a> {
    Grant(&'a [Keyword]),
    GrantOne(Keyword),
    Remove(&'a [Keyword]),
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
