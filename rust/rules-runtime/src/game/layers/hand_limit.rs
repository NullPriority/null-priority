//! Derive the active player's cleanup hand limit from live rule sources.

use super::facts::{CharacteristicRead, active_source_abilities};
use crate::game::artifacts::{AbilityKind, Catalog};
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum HandLimit {
    Limited(usize),
    Unlimited,
}

impl HandLimit {
    /// CR 402.2: "no maximum hand size" overrides any fixed maximum hand size.
    #[allow(dead_code)]
    pub(crate) const fn with_fixed(self, value: usize) -> Self {
        match self {
            Self::Unlimited => Self::Unlimited,
            Self::Limited(_) => Self::Limited(value),
        }
    }

    /// Apply a signed hand-size modifier, clamping limited results at a floor of 0.
    /// `Unlimited` remains `Unlimited` (CR 402.2).
    #[allow(dead_code)]
    pub(crate) fn with_delta(self, delta: i64) -> Self {
        match self {
            Self::Unlimited => Self::Unlimited,
            Self::Limited(current) => {
                let base = i64::try_from(current).unwrap_or(i64::MAX);
                let adjusted = base.saturating_add(delta).max(0);
                Self::Limited(usize::try_from(adjusted).unwrap_or(usize::MAX))
            }
        }
    }

    /// Enforce a minimum hand-size floor (e.g. "maximum hand size is at least N").
    #[allow(dead_code)]
    pub(crate) const fn with_floor(self, min: usize) -> Self {
        match self {
            Self::Unlimited => Self::Unlimited,
            Self::Limited(current) => Self::Limited(if current < min { min } else { current }),
        }
    }
}

pub(crate) fn hand_limit(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<HandLimit, Error> {
    let baseline = state.player(seat)?.max_hand_size;
    let read = CharacteristicRead::new(state, catalog);
    for card in state.battlefield().filter(|card| card.controller == seat) {
        if active_source_abilities(&read, card.reference())?.is_some_and(|active| {
            active
                .programs
                .iter()
                .any(|ability| matches!(ability.kind, AbilityKind::UnlimitedHandSize))
        }) {
            return Ok(HandLimit::Unlimited);
        }
    }
    Ok(HandLimit::Limited(baseline))
}

/// Evaluate cleanup hand limit applying optional fixed overrides, additive deltas,
/// and minimum floors while preserving CR 402.2 `Unlimited` precedence.
#[allow(dead_code)]
pub(crate) fn hand_limit_with_modifiers(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    fixed_override: Option<usize>,
    deltas: &[i64],
    floors: &[usize],
) -> Result<HandLimit, Error> {
    let mut limit = hand_limit(state, catalog, seat)?;
    if limit == HandLimit::Unlimited {
        return Ok(HandLimit::Unlimited);
    }
    if let Some(fixed) = fixed_override {
        limit = limit.with_fixed(fixed);
    }
    for &delta in deltas {
        limit = limit.with_delta(delta);
    }
    for &floor in floors {
        limit = limit.with_floor(floor);
    }
    Ok(limit)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hand_limit_modifiers_floor_at_zero_and_preserve_unlimited() {
        assert_eq!(HandLimit::Limited(7).with_delta(-10), HandLimit::Limited(0));
        assert_eq!(HandLimit::Limited(7).with_delta(2), HandLimit::Limited(9));
        assert_eq!(
            HandLimit::Limited(7)
                .with_fixed(5)
                .with_delta(-3)
                .with_floor(4),
            HandLimit::Limited(4)
        );
        assert_eq!(
            HandLimit::Unlimited
                .with_fixed(0)
                .with_delta(-7)
                .with_floor(10),
            HandLimit::Unlimited
        );
    }
}
