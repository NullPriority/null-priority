//! CR 614 / CR 616 static replacement rules for life-gain and life-loss events
//! (`event = "life.change"`).

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::EventError;
use crate::game::artifacts::{AbilityKind, Catalog};
use crate::game::layers;
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{Error, ErrorCode};

/// Which player's life change a static replacement rule modifies.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LifeReplacementPlayerScope {
    /// Only the controller of the permanent carrying this replacement rule.
    Controller,
    /// Only opponents of the controller of the permanent carrying this rule.
    Opponent,
    /// Any player.
    Any,
}

impl LifeReplacementPlayerScope {
    /// Returns whether `affected` matches this scope relative to `controller`.
    pub fn matches(self, affected: SeatId, controller: SeatId) -> bool {
        match self {
            Self::Controller => affected == controller,
            Self::Opponent => affected != controller,
            Self::Any => true,
        }
    }
}

/// Static replacement rule modifying life gain or life loss events (CR 614).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LifeReplacementRule {
    /// "If you would gain life, you gain that much life plus `addition` instead."
    GainAdd {
        scope: LifeReplacementPlayerScope,
        addition: u32,
    },
    /// "If you would gain life, you gain `multiplier` times that much life instead"
    /// (with `multiplier == 0` representing "gains no life instead").
    GainMultiply {
        scope: LifeReplacementPlayerScope,
        multiplier: u32,
    },
    /// "If an opponent would gain life, that player loses that much life instead."
    GainToLoss {
        scope: LifeReplacementPlayerScope,
    },
    /// "If an opponent would lose life [during your turn], they lose `multiplier`
    /// times that much life instead."
    LossMultiply {
        scope: LifeReplacementPlayerScope,
        multiplier: u32,
        #[serde(default)]
        during_controller_turn_only: bool,
    },
    /// "You gain life rather than lose life from radiation."
    RadiationLossToGain {
        scope: LifeReplacementPlayerScope,
    },
    /// CR 119.8: "Players / your opponents can't gain life."
    /// Prohibits life gain completely before replacement effects (e.g. Tainted
    /// Remedy, Boon Reflection) can apply.
    GainProhibited {
        scope: LifeReplacementPlayerScope,
    },
    /// CR 119.9: "Your life total can't change. (You can't gain or lose life.
    /// You can't pay any amount of life except 0.)"
    LifeTotalCantChange {
        scope: LifeReplacementPlayerScope,
    },
    /// Alters the life-loss result of damage without changing the damage dealt.
    ControllerDamageLifeFloor,
}

impl LifeReplacementRule {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    /// Reject degenerate no-op replacement parameters at catalog validation time.
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::GainAdd { addition, .. } => {
                if *addition == 0 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "life gain addition replacement must be positive",
                    ));
                }
            }
            Self::GainMultiply { multiplier, .. } => {
                if *multiplier == 1 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "life gain multiplier replacement cannot be 1",
                    ));
                }
            }
            Self::LossMultiply { multiplier, .. } => {
                if *multiplier == 1 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "life loss multiplier replacement cannot be 1",
                    ));
                }
            }
            Self::GainToLoss { .. }
            | Self::RadiationLossToGain { .. }
            | Self::GainProhibited { .. }
            | Self::LifeTotalCantChange { .. }
            | Self::ControllerDamageLifeFloor => {}
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TurnGainProhibition {
    turn: u64,
    players: BTreeSet<SeatId>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    locked_totals: BTreeSet<SeatId>,
}

impl TurnGainProhibition {
    pub(super) fn valid_for_turn(&self, turn: u64) -> bool {
        self.turn == turn && !self.players.is_empty() && self.locked_totals.is_subset(&self.players)
    }
}

pub(crate) fn prohibit_life_gain_this_turn(state: &mut State, actor: SeatId, opponents_only: bool) {
    let turn = state.turn_sequence();
    let players: BTreeSet<_> = crate::game::scheduler::apnap_order(state).into_iter()
        .filter(|seat| !opponents_only || *seat != actor).collect();
    if players.is_empty() {
        return;
    }
    let rule = state.events.life_gain_prohibition.get_or_insert_with(|| TurnGainProhibition {
        turn, players: BTreeSet::new(), locked_totals: BTreeSet::new(),
    });
    rule.players.extend(players);
}

pub(crate) fn lock_life_total_this_turn(state: &mut State, seat: SeatId) {
    let turn = state.turn_sequence();
    let rule = state.events.life_gain_prohibition.get_or_insert_with(|| TurnGainProhibition {
        turn, players: BTreeSet::new(), locked_totals: BTreeSet::new(),
    });
    rule.players.insert(seat);
    rule.locked_totals.insert(seat);
}

fn turn_locks_life_total(state: &State, seat: SeatId) -> bool {
    state.events.life_gain_prohibition.as_ref().is_some_and(|rule|
        rule.turn == state.turn_sequence() && rule.locked_totals.contains(&seat))
}

pub(crate) fn expire_life_gain_prohibitions(state: &mut State) {
    state.events.life_gain_prohibition = None;
}

fn turn_prohibits_gain(state: &State, seat: SeatId) -> bool {
    state.events.life_gain_prohibition.as_ref().is_some_and(|rule|
        rule.turn == state.turn_sequence() && rule.players.contains(&seat))
}

/// Final net outcome of replacing a single player's life-gain or life-loss event.
/// Exactly one of `gain` or `loss` will be non-zero for a replaced positive event,
/// or both will be `0` if the event was replaced with no life change.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct LifeChangeResolution {
    pub gain: u32,
    pub loss: u32,
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct ActiveLifeRule {
    provider: ObjectRef,
    controller: SeatId,
    ability_id: String,
    rule: LifeReplacementRule,
}

fn collect_active_life_rules(state: &State, catalog: &Catalog) -> Result<Vec<ActiveLifeRule>, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(Vec::new());
    }
    let read = layers::CharacteristicRead::new(state, catalog);
    let mut rules = Vec::new();
    for permanent in state.battlefield() {
        let source_ref = permanent.reference();
        let Some(abilities) = layers::active_source_abilities(&read, source_ref)
            .map_err(EventError::Dependency)?
        else {
            continue;
        };
        for ability in abilities.programs {
            if let AbilityKind::LifeReplacement { rule } = &ability.kind {
                rules.push(ActiveLifeRule {
                    provider: source_ref,
                    controller: permanent.controller,
                    ability_id: ability.id.clone(),
                    rule: *rule,
                });
            }
        }
    }
    rules.sort_by(|left, right| {
        (left.provider, &left.ability_id).cmp(&(right.provider, &right.ability_id))
    });
    Ok(rules)
}

fn apply_gain_rules_inner(
    affected: SeatId,
    mut amount: u32,
    active_player: SeatId,
    rules: &[ActiveLifeRule],
    used: &mut BTreeSet<(ObjectRef, String)>,
) -> Result<LifeChangeResolution, EventError> {
    if amount == 0 {
        return Ok(LifeChangeResolution::default());
    }

    // 0. CR 119.8 / CR 119.9 prohibitions short-circuit before any replacement effect
    //    (e.g. Tibalt, Erebos, Leyline of Punishment, Platinum Emperion vs Tainted Remedy).
    for entry in rules {
        if let LifeReplacementRule::GainProhibited { scope }
        | LifeReplacementRule::LifeTotalCantChange { scope } = entry.rule
            && scope.matches(affected, entry.controller)
        {
            return Ok(LifeChangeResolution::default());
        }
    }

    // 1. Additive gain replacements (e.g. Pest Rescuer, Angel of Vitality).
    for entry in rules {
        if let LifeReplacementRule::GainAdd { scope, addition } = entry.rule
            && scope.matches(affected, entry.controller)
            && used.insert((entry.provider, entry.ability_id.clone()))
        {
            amount = amount
                .checked_add(addition)
                .ok_or(EventError::Invalid("life gain replacement overflow"))?;
        }
    }

    // 2. Positive multiplicative gain replacements (e.g. Rhox Faithmender, The Wind Crystal).
    for entry in rules {
        if let LifeReplacementRule::GainMultiply { scope, multiplier } = entry.rule
            && multiplier >= 2
            && scope.matches(affected, entry.controller)
            && used.insert((entry.provider, entry.ability_id.clone()))
        {
            amount = amount
                .checked_mul(multiplier)
                .ok_or(EventError::Invalid("life gain replacement overflow"))?;
        }
    }

    // 3. Zeroing gain replacements (e.g. Sulfuric Vortex: "gains no life instead").
    for entry in rules {
        if let LifeReplacementRule::GainMultiply {
            scope,
            multiplier: 0,
        } = entry.rule
            && scope.matches(affected, entry.controller)
            && used.insert((entry.provider, entry.ability_id.clone()))
        {
            return Ok(LifeChangeResolution::default());
        }
    }

    // 4. Gain-to-loss conversions (e.g. Tainted Remedy, Plague Drone).
    for entry in rules {
        if let LifeReplacementRule::GainToLoss { scope } = entry.rule
            && scope.matches(affected, entry.controller)
            && used.insert((entry.provider, entry.ability_id.clone()))
        {
            return apply_loss_rules_inner(
                affected,
                amount,
                false,
                active_player,
                rules,
                used,
            );
        }
    }

    Ok(LifeChangeResolution {
        gain: amount,
        loss: 0,
    })
}

fn apply_loss_rules_inner(
    affected: SeatId,
    mut amount: u32,
    is_radiation: bool,
    active_player: SeatId,
    rules: &[ActiveLifeRule],
    used: &mut BTreeSet<(ObjectRef, String)>,
) -> Result<LifeChangeResolution, EventError> {
    if amount == 0 {
        return Ok(LifeChangeResolution::default());
    }

    // 0. CR 119.9: life total can't change (e.g. Platinum Emperion).
    for entry in rules {
        if let LifeReplacementRule::LifeTotalCantChange { scope } = entry.rule
            && scope.matches(affected, entry.controller)
        {
            return Ok(LifeChangeResolution::default());
        }
    }

    // 1. Radiation loss-to-gain conversion (e.g. Strong, the Brutish Thespian).
    if is_radiation {
        for entry in rules {
            if let LifeReplacementRule::RadiationLossToGain { scope } = entry.rule
                && scope.matches(affected, entry.controller)
                && used.insert((entry.provider, entry.ability_id.clone()))
            {
                return apply_gain_rules_inner(affected, amount, active_player, rules, used);
            }
        }
    }

    // 2. Multiplicative loss replacements (e.g. Bloodletter of Aclazotz).
    for entry in rules {
        if let LifeReplacementRule::LossMultiply {
            scope,
            multiplier,
            during_controller_turn_only,
        } = entry.rule
            && scope.matches(affected, entry.controller)
            && (!during_controller_turn_only || active_player == entry.controller)
            && !used.contains(&(entry.provider, entry.ability_id.clone()))
        {
            used.insert((entry.provider, entry.ability_id.clone()));
            amount = amount
                .checked_mul(multiplier)
                .ok_or(EventError::Invalid("life loss replacement overflow"))?;
            if amount == 0 {
                return Ok(LifeChangeResolution::default());
            }
        }
    }

    Ok(LifeChangeResolution {
        gain: 0,
        loss: amount,
    })
}

/// Resolve all active battlefield static replacement rules affecting a life gain
/// by `seat` of `amount`.
pub fn resolve_life_gain(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
) -> Result<LifeChangeResolution, EventError> {
    if amount == 0 || turn_prohibits_gain(state, seat) {
        return Ok(LifeChangeResolution::default());
    }
    let rules = collect_active_life_rules(state, catalog)?;
    if rules.is_empty() {
        return Ok(LifeChangeResolution { gain: amount, loss: 0 });
    }
    let mut used = BTreeSet::new();
    apply_gain_rules_inner(seat, amount, state.active_player(), &rules, &mut used)
}

/// Returns whether an active battlefield static rule prohibits `seat` from
/// gaining life (CR 119.8 `GainProhibited`, CR 119.9 `LifeTotalCantChange`, or
/// zeroing replacement `GainMultiply { multiplier: 0 }`).
/// Under CR 119.7 / 701.12a, a player who can't gain life cannot complete a
/// life exchange that would increase their life total.
pub fn is_life_gain_prohibited(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<bool, EventError> {
    if turn_prohibits_gain(state, seat) {
        return Ok(true);
    }
    let rules = collect_active_life_rules(state, catalog)?;
    Ok(rules.iter().any(|entry| match entry.rule {
        LifeReplacementRule::GainProhibited { scope }
        | LifeReplacementRule::LifeTotalCantChange { scope }
        | LifeReplacementRule::GainMultiply {
            scope,
            multiplier: 0,
        } => scope.matches(seat, entry.controller),
        _ => false,
    }))
}

/// Returns whether an active battlefield static rule locks `seat`'s life total
/// under CR 119.9 (e.g. Platinum Emperion: "Your life total can't change").
pub fn is_life_total_locked(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<bool, EventError> {
    if turn_locks_life_total(state, seat) {
        return Ok(true);
    }
    let rules = collect_active_life_rules(state, catalog)?;
    Ok(rules.iter().any(|entry| {
        matches!(
            entry.rule,
            LifeReplacementRule::LifeTotalCantChange { scope }
                if scope.matches(seat, entry.controller)
        )
    }))
}

/// The damage owner checks this before any members of the batch mutate the board.
pub(super) fn has_controller_damage_life_floor(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<bool, EventError> {
    Ok(collect_active_life_rules(state, catalog)?.iter().any(|entry|
        entry.controller == seat && entry.rule == LifeReplacementRule::ControllerDamageLifeFloor))
}

/// Resolve all active battlefield static replacement rules affecting a life loss
/// by `seat` of `amount` (`is_radiation` enables radiation loss-to-gain rules).
pub fn resolve_life_loss(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    is_radiation: bool,
) -> Result<LifeChangeResolution, EventError> {
    if amount == 0 || turn_locks_life_total(state, seat) {
        return Ok(LifeChangeResolution::default());
    }
    let rules = collect_active_life_rules(state, catalog)?;
    if rules.is_empty() {
        return Ok(LifeChangeResolution {
            gain: 0,
            loss: amount,
        });
    }
    if is_radiation && turn_prohibits_gain(state, seat) && rules.iter().any(|entry|
        matches!(entry.rule, LifeReplacementRule::RadiationLossToGain { scope }
            if scope.matches(seat, entry.controller)))
    {
        return Ok(LifeChangeResolution::default());
    }
    let mut used = BTreeSet::new();
    apply_loss_rules_inner(
        seat,
        amount,
        is_radiation,
        state.active_player(),
        &rules,
        &mut used,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;

    fn make_rule(id: u64, controller: SeatId, ability: &str, rule: LifeReplacementRule) -> ActiveLifeRule {
        ActiveLifeRule {
            provider: ObjectRef {
                id: ObjectId(id),
                incarnation: 0,
            },
            controller,
            ability_id: ability.to_string(),
            rule,
        }
    }

    #[test]
    fn gain_add_and_double_apply_once_each() {
        let a = SeatId(0);
        let rules = vec![
            make_rule(
                1,
                a,
                "pest",
                LifeReplacementRule::GainAdd {
                    scope: LifeReplacementPlayerScope::Controller,
                    addition: 1,
                },
            ),
            make_rule(
                2,
                a,
                "rhox",
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 2,
                },
            ),
        ];
        let mut used = BTreeSet::new();
        let res = apply_gain_rules_inner(a, 3, a, &rules, &mut used).unwrap();
        assert_eq!(res, LifeChangeResolution { gain: 8, loss: 0 });
        assert_eq!(used.len(), 2);
    }

    #[test]
    fn gain_zero_overrides_add_and_double_for_all_players() {
        let a = SeatId(0);
        let b = SeatId(1);
        let rules = vec![
            make_rule(
                1,
                a,
                "angel",
                LifeReplacementRule::GainAdd {
                    scope: LifeReplacementPlayerScope::Controller,
                    addition: 1,
                },
            ),
            make_rule(
                2,
                b,
                "vortex",
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Any,
                    multiplier: 0,
                },
            ),
        ];
        let mut used = BTreeSet::new();
        assert_eq!(
            apply_gain_rules_inner(a, 5, a, &rules, &mut used).unwrap(),
            LifeChangeResolution { gain: 0, loss: 0 }
        );
    }

    #[test]
    fn gain_to_loss_opponent_chains_into_loss_multiplier_on_controller_turn() {
        let a = SeatId(0);
        let b = SeatId(1);
        let rules = vec![
            make_rule(
                1,
                a,
                "tainted",
                LifeReplacementRule::GainToLoss {
                    scope: LifeReplacementPlayerScope::Opponent,
                },
            ),
            make_rule(
                2,
                a,
                "bloodletter",
                LifeReplacementRule::LossMultiply {
                    scope: LifeReplacementPlayerScope::Opponent,
                    multiplier: 2,
                    during_controller_turn_only: true,
                },
            ),
        ];
        // On controller's turn: opponent's 4 life gain -> 4 loss -> 8 loss.
        let mut used = BTreeSet::new();
        assert_eq!(
            apply_gain_rules_inner(b, 4, a, &rules, &mut used).unwrap(),
            LifeChangeResolution { gain: 0, loss: 8 }
        );
        // On opponent's turn: Bloodletter does not apply -> 4 loss only.
        let mut used = BTreeSet::new();
        assert_eq!(
            apply_gain_rules_inner(b, 4, b, &rules, &mut used).unwrap(),
            LifeChangeResolution { gain: 0, loss: 4 }
        );
        // Controller gaining life is unaffected by opponent-scoped rules.
        let mut used = BTreeSet::new();
        assert_eq!(
            apply_gain_rules_inner(a, 4, a, &rules, &mut used).unwrap(),
            LifeChangeResolution { gain: 4, loss: 0 }
        );
    }

    #[test]
    fn radiation_loss_to_gain_chains_into_gain_doubler() {
        let a = SeatId(0);
        let rules = vec![
            make_rule(
                1,
                a,
                "strong",
                LifeReplacementRule::RadiationLossToGain {
                    scope: LifeReplacementPlayerScope::Controller,
                },
            ),
            make_rule(
                2,
                a,
                "wind_crystal",
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 2,
                },
            ),
        ];
        // Radiation loss of 3 becomes gain of 3, doubled to 6.
        let mut used = BTreeSet::new();
        assert_eq!(
            apply_loss_rules_inner(a, 3, true, a, &rules, &mut used).unwrap(),
            LifeChangeResolution { gain: 6, loss: 0 }
        );
        // Non-radiation loss stays a loss of 3.
        let mut used = BTreeSet::new();
        assert_eq!(
            apply_loss_rules_inner(a, 3, false, a, &rules, &mut used).unwrap(),
            LifeChangeResolution { gain: 0, loss: 3 }
        );
    }

    #[test]
    fn validate_rejects_noop_rules() {
        assert!(
            LifeReplacementRule::GainAdd {
                scope: LifeReplacementPlayerScope::Controller,
                addition: 0,
            }
            .validate()
            .is_err()
        );
        assert!(
            LifeReplacementRule::GainMultiply {
                scope: LifeReplacementPlayerScope::Controller,
                multiplier: 1,
            }
            .validate()
            .is_err()
        );
        assert!(
            LifeReplacementRule::LossMultiply {
                scope: LifeReplacementPlayerScope::Opponent,
                multiplier: 1,
                during_controller_turn_only: false,
            }
            .validate()
            .is_err()
        );
        assert!(
            LifeReplacementRule::GainMultiply {
                scope: LifeReplacementPlayerScope::Any,
                multiplier: 0,
            }
            .validate()
            .is_ok()
        );
        assert!(
            LifeReplacementRule::GainMultiply {
                scope: LifeReplacementPlayerScope::Controller,
                multiplier: 2,
            }
            .validate()
            .is_ok()
        );
    }

    #[test]
    fn gain_prohibition_matches_only_zero_multiplier_rules() {
        let a = SeatId(0);
        let b = SeatId(1);
        let non_prohibiting = vec![
            make_rule(
                1,
                b,
                "remedy",
                LifeReplacementRule::GainToLoss {
                    scope: LifeReplacementPlayerScope::Opponent,
                },
            ),
            make_rule(
                2,
                a,
                "rhox",
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 2,
                },
            ),
        ];
        assert!(!non_prohibiting.iter().any(|entry| matches!(
            entry.rule,
            LifeReplacementRule::GainMultiply {
                scope,
                multiplier: 0,
            } if scope.matches(a, entry.controller)
        )));
        let prohibiting = vec![make_rule(
            3,
            b,
            "vortex",
            LifeReplacementRule::GainMultiply {
                scope: LifeReplacementPlayerScope::Any,
                multiplier: 0,
            },
        )];
        assert!(prohibiting.iter().any(|entry| matches!(
            entry.rule,
            LifeReplacementRule::GainMultiply {
                scope,
                multiplier: 0,
            } if scope.matches(a, entry.controller)
        )));
    }

    #[test]
    fn gain_prohibited_blocks_gain_to_loss_and_life_total_locked_blocks_both() {
        let a = SeatId(0);
        let b = SeatId(1);
        let rules = vec![
            make_rule(
                1,
                b,
                "tibalt",
                LifeReplacementRule::GainProhibited {
                    scope: LifeReplacementPlayerScope::Opponent,
                },
            ),
            make_rule(
                2,
                b,
                "remedy",
                LifeReplacementRule::GainToLoss {
                    scope: LifeReplacementPlayerScope::Opponent,
                },
            ),
        ];
        // CR 119.8: Tibalt prevents Tainted Remedy from turning opponent's gain into loss.
        let mut used = BTreeSet::new();
        assert_eq!(
            apply_gain_rules_inner(a, 5, a, &rules, &mut used).unwrap(),
            LifeChangeResolution { gain: 0, loss: 0 }
        );
        assert!(used.is_empty());
        // Controller of Tibalt can still gain life.
        let mut used = BTreeSet::new();
        assert_eq!(
            apply_gain_rules_inner(b, 5, b, &rules, &mut used).unwrap(),
            LifeChangeResolution { gain: 5, loss: 0 }
        );

        // CR 119.9: Platinum Emperion blocks both gain and loss before replacements.
        let lock_rules = vec![
            make_rule(
                3,
                a,
                "emperion",
                LifeReplacementRule::LifeTotalCantChange {
                    scope: LifeReplacementPlayerScope::Controller,
                },
            ),
            make_rule(
                4,
                b,
                "bloodletter",
                LifeReplacementRule::LossMultiply {
                    scope: LifeReplacementPlayerScope::Opponent,
                    multiplier: 2,
                    during_controller_turn_only: false,
                },
            ),
            make_rule(
                5,
                b,
                "remedy",
                LifeReplacementRule::GainToLoss {
                    scope: LifeReplacementPlayerScope::Opponent,
                },
            ),
        ];
        let mut used = BTreeSet::new();
        assert_eq!(
            apply_gain_rules_inner(a, 4, a, &lock_rules, &mut used).unwrap(),
            LifeChangeResolution { gain: 0, loss: 0 }
        );
        assert!(used.is_empty());
        assert_eq!(
            apply_loss_rules_inner(a, 4, false, b, &lock_rules, &mut used).unwrap(),
            LifeChangeResolution { gain: 0, loss: 0 }
        );
        assert!(used.is_empty());
        // Opponent is unaffected by controller-scoped Emperion.
        assert_eq!(
            apply_loss_rules_inner(b, 4, false, a, &lock_rules, &mut used).unwrap(),
            LifeChangeResolution { gain: 0, loss: 4 }
        );

        assert!(
            LifeReplacementRule::GainProhibited {
                scope: LifeReplacementPlayerScope::Any,
            }
            .validate()
            .is_ok()
        );
        assert!(
            LifeReplacementRule::LifeTotalCantChange {
                scope: LifeReplacementPlayerScope::Controller,
            }
            .validate()
            .is_ok()
        );
    }
}
