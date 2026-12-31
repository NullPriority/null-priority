//! Combined Saga chapter trigger specs (e.g. `saga.chapter.1_2` on Death in Heaven).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};

use crate::lowering::context::{LoweringError, LoweringResult};
use crate::lowering::saga::parse_combined_saga_chapter_event as saga_parse_combined_chapter;

pub(crate) const MIN_SAGA_EXT_SCHEMA_VERSION: u16 = 6;

// ---------------------------------------------------------------------------
// Combined chapter trigger spec (e.g. `saga.chapter.1_2` on Death in Heaven)
// ---------------------------------------------------------------------------

/// Validated single or combined chapter event specification.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) struct CombinedSagaChapterSpec {
    pub(crate) event: String,
    pub(crate) chapters: Vec<u8>,
}

impl CombinedSagaChapterSpec {
    pub(crate) fn is_combined(&self) -> bool {
        self.chapters.len() > 1
    }
}

/// Parse a `saga.chapter.<N>` or `saga.chapter.<A>_<B>` trigger event into a validated
/// [`CombinedSagaChapterSpec`] using `lowering::saga::parse_combined_saga_chapter_event`.
pub(crate) fn parse_combined_chapter_spec(
    event: &str,
    schema_version: u16,
) -> LoweringResult<CombinedSagaChapterSpec> {
    if schema_version < MIN_SAGA_EXT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "combined Saga chapter trigger requires schema-v6",
        ));
    }
    let chapters = saga_parse_combined_chapter(event)?;
    Ok(CombinedSagaChapterSpec {
        event: event.to_string(),
        chapters,
    })
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn combined_chapter_event_parses_single_and_combined_and_rejects_invalid() {
        let combined = parse_combined_chapter_spec("saga.chapter.1_2", 6).expect("valid 1_2");
        assert_eq!(combined.chapters, vec![1, 2]);
        assert!(combined.is_combined());

        let single = parse_combined_chapter_spec("saga.chapter.3", 6).expect("valid 3");
        assert_eq!(single.chapters, vec![3]);
        assert!(!single.is_combined());

        assert!(parse_combined_chapter_spec("saga.chapter.1_2", 5).is_err());
        assert!(parse_combined_chapter_spec("saga.chapter.2_1", 6).is_err());
        assert!(parse_combined_chapter_spec("saga.chapter.0", 6).is_err());
    }
}
