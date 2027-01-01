//! Immutable keywords program contracts.

use crate::artifacts::Keyword;

pub fn keywords_unique(keywords: &[Keyword]) -> bool {
    keywords
        .iter()
        .enumerate()
        .all(|(index, keyword)| !keywords[..index].contains(keyword))
}
