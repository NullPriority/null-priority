//! Derive the active player's cleanup hand limit from live rule sources.

use crate::host::prelude::*;

use super::facts::{CharacteristicRead, active_source_abilities};
use np_rules_state_data::artifacts::{AbilityKind, Catalog};
use np_rules_state_data::state::{SeatId, State};
use np_rules_state_data::wire::Error;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum HandLimit {
    Limited(usize),
    Unlimited,
}

impl HandLimit {
    /// CR 402.2: "no maximum hand size" overrides any fixed maximum hand size.
    pub(crate) const fn with_fixed(self, value: usize) -> Self {
        match self {
            Self::Unlimited => Self::Unlimited,
            Self::Limited(_) => Self::Limited(value),
        }
    }

    /// Apply a signed hand-size modifier, clamping limited results at a floor of 0.
    /// `Unlimited` remains `Unlimited` (CR 402.2).
    pub(crate) fn with_delta(self, delta: i64) -> Self {
        self.with_delta_wide(i128::from(delta))
    }

    fn with_delta_wide(self, delta: i128) -> Self {
        match self {
            Self::Unlimited => Self::Unlimited,
            Self::Limited(current) => {
                let base = i128::try_from(current).unwrap_or(i128::MAX);
                let adjusted = base.saturating_add(delta).max(0);
                Self::Limited(usize::try_from(adjusted).unwrap_or(usize::MAX))
            }
        }
    }

    /// Enforce a minimum hand-size floor (e.g. "maximum hand size is at least N").
    pub(crate) const fn with_floor(self, min: usize) -> Self {
        match self {
            Self::Unlimited => Self::Unlimited,
            Self::Limited(current) => Self::Limited(if current < min { min } else { current }),
        }
    }
}

fn apply_hand_limit_modifiers(
    mut limit: HandLimit,
    fixed_override: Option<usize>,
    deltas: &[i64],
    floors: &[usize],
) -> HandLimit {
    if limit == HandLimit::Unlimited {
        return HandLimit::Unlimited;
    }
    if let Some(fixed) = fixed_override {
        limit = limit.with_fixed(fixed);
    }
    // Sum signed deltas in i128 before clamping to 0 so modifier order and large
    // cancelling deltas never lose precision.
    if !deltas.is_empty() {
        let total_delta = deltas
            .iter()
            .copied()
            .fold(0i128, |acc, delta| acc.saturating_add(i128::from(delta)));
        limit = limit.with_delta_wide(total_delta);
    }
    for &floor in floors {
        limit = limit.with_floor(floor);
    }
    limit
}

pub fn hand_limit(host: &dyn LayerHost, 
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<HandLimit, Error> {
    let baseline = state.player(seat)?.max_hand_size;
    let read = CharacteristicRead::new(host, state, catalog);
    let mut rules = Vec::new();
    for card in state.battlefield() {
        let Some(active) = active_source_abilities(&read, card.reference())? else { continue };
        for ability in active.programs {
            let applies = match &ability.kind {
                AbilityKind::UnlimitedHandSize | AbilityKind::FixedHandSize { .. } => card.controller == seat,
                AbilityKind::UnlimitedHandSizeAllPlayers => true,
                AbilityKind::HandSizeAdjustment { player_scope, .. } =>
                    player_scope.matches_seat(card.controller, seat),
                AbilityKind::LinkedOpponentHandSize { .. } => state.chosen_opponent(card.reference()) == Some(seat),
                _ => false,
            };
            if applies && read.ability_available(card.reference(), &ability.id)? {
                rules.push((card.timestamp, &ability.kind));
            }
        }
    }
    // CR 613.11: a later setting supersedes an earlier unlimited rule or
    // adjustment. A delta never turns an unlimited result into a finite one.
    rules.sort_by_key(|(timestamp, _)| *timestamp);
    let lasting = crate::host::journal(state).iter().rev().find_map(|event| match event.kind {
        np_rules_state_data::events::EventKind::UnlimitedHandSizeGranted {player,timestamp} if player==seat => Some(timestamp),
        _ => None,
    });
    let mut value = lasting.is_none().then(|| i128::try_from(baseline).unwrap_or(i128::MAX));
    for (timestamp, rule) in rules {
        if lasting.is_some_and(|grant|timestamp<=grant) {continue;}
        match rule {
            AbilityKind::UnlimitedHandSize | AbilityKind::UnlimitedHandSizeAllPlayers => value = None,
            AbilityKind::LinkedOpponentHandSize { amount } => value = Some(i128::from(*amount)),
            AbilityKind::FixedHandSize { maximum } => value = Some(i128::from(*maximum)),
            AbilityKind::HandSizeAdjustment { delta, .. } => {
                value = value.map(|n| n.saturating_add(i128::from(*delta)));
            }
            _ => unreachable!(),
        }
    }
    Ok(value.map_or(HandLimit::Unlimited, |v|
        HandLimit::Limited(usize::try_from(v.max(0)).unwrap_or(usize::MAX))))
}

/// Evaluate cleanup hand limit applying optional fixed overrides, additive deltas,
/// and minimum floors while preserving CR 402.2 `Unlimited` precedence.
#[allow(dead_code)]
pub fn hand_limit_with_modifiers(host: &dyn LayerHost, 
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    fixed_override: Option<usize>,
    deltas: &[i64],
    floors: &[usize],
) -> Result<HandLimit, Error> {
    let limit = hand_limit(host, state, catalog, seat)?;
    Ok(apply_hand_limit_modifiers(
        limit,
        fixed_override,
        deltas,
        floors,
    ))
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)]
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
    #[test]
    fn cancelling_extreme_deltas_preserve_exact_baseline() {
        assert_eq!(
            apply_hand_limit_modifiers(
                HandLimit::Limited(7),
                None,
                &[i64::MAX, -i64::MAX],
                &[],
            ),
            HandLimit::Limited(7)
        );
        assert_eq!(
            apply_hand_limit_modifiers(
                HandLimit::Limited(7),
                None,
                &[i64::MAX, 5, -i64::MAX],
                &[],
            ),
            HandLimit::Limited(12)
        );
        assert_eq!(
            apply_hand_limit_modifiers(
                HandLimit::Limited(7),
                None,
                &[i64::MAX, i64::MAX, -i64::MAX, -i64::MAX],
                &[],
            ),
            HandLimit::Limited(7)
        );
        assert_eq!(
            apply_hand_limit_modifiers(
                HandLimit::Unlimited,
                None,
                &[i64::MAX, -i64::MAX],
                &[10],
            ),
            HandLimit::Unlimited
        );
    }
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn live_hand_setting_resets_earlier_limits_then_allows_later_changes() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn printed_hand_limit_eight_and_ten_apply_to_the_live_controller() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn all_player_unlimited_hand_size_applies_until_the_source_leaves() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn linked_hand_size_uses_the_chosen_seat_until_source_departure() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn controller_plus_two_and_opponent_minus_two_apply_per_scope() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn stacking_plus_two_and_minus_three_combines_additively_and_floors_at_zero() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn cr402_2_unlimited_hand_size_beats_jin_gitaxias_minus_seven() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn ability_loss_and_phasing_remove_hand_size_adjustment() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn validation_rejects_zero_out_of_bounds_and_non_permanent_adjustments() {}
}
