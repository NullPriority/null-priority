//! Authored replacement of a draw attempt.

use np_game_types::error::EventError;
use serde::{Deserialize, Serialize};

/// Typed specification for dredge, draw-multiplication, and empty-library win
/// draw replacements (`W6M4B-Spec-DredgeDraw`).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum DrawReplacementSpec {
    /// CR 702.52a: Instead of drawing a card, mill `mill_count` cards and
    /// return the dredge source card from graveyard to hand.
    Dredge {
        mill_count: u32,
    },
    /// CR 614.6: Multiply each affected draw by `factor`. When
    /// `after_first_in_own_draw_step` is true (e.g. Teferi's Ageless Insight),
    /// the player's first draw in each of their own draw steps is not replaced.
    MultiplyDraws {
        factor: u32,
        #[serde(default)]
        after_first_in_own_draw_step: bool,
    },
    /// Instead of drawing from an empty library, the drawing player wins the
    /// game (e.g. Laboratory Maniac / Jace, Wielder of Mysteries).
    WinEmptyLibrary,
    ExileTopTwoForTurnPlay,
}

impl DrawReplacementSpec {
    pub fn validate(self) -> Result<(), EventError> {
        match self {
            Self::Dredge { mill_count } => {
                if mill_count == 0 {
                    return Err(EventError::Invalid("dredge mill count must be positive"));
                }
                Ok(())
            }
            Self::MultiplyDraws { factor, .. } => {
                if factor == 0 {
                    return Err(EventError::Invalid(
                        "draw multiplier factor must be positive",
                    ));
                }
                Ok(())
            }
            Self::WinEmptyLibrary | Self::ExileTopTwoForTurnPlay => Ok(()),
        }
    }

    /// True when this spec replaces a draw attempt with a non-draw event
    /// (suppressing `EventKind::CardDrawn`).
    pub fn replaces_draw(self) -> bool {
        matches!(
            self,
            Self::Dredge { .. } | Self::WinEmptyLibrary | Self::ExileTopTwoForTurnPlay
        )
    }
}
