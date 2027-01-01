//! V3 estimates from observed operands. Target validation stays with Actions.

use std::collections::{BTreeMap, BTreeSet};

use _np_rules_native::game::artifacts::{Keyword, Operation};
use _np_rules_native::game::scheduler::Step;
use _np_rules_native::game::state::SeatId;
use _np_rules_native::game::view::{CardView, GroupThreatKind, Observation};
use _np_rules_native::game::wire::{Offer, Target};
use super::{MAX_ADVICE_OPERATIONS, battlefield_card, priority};

const MAX_STACK_TARGETS: usize = 128;

#[derive(Default)]
struct ModifierEstimate {
    power: i32,
    toughness: i32,
    keywords: BTreeSet<Keyword>,
}

impl ModifierEstimate {
    fn add(&mut self, power: i32, toughness: i32, keywords: &[Keyword]) {
        self.power = self.power.saturating_add(power);
        self.toughness = self.toughness.saturating_add(toughness);
        self.keywords.extend(keywords.iter().copied());
    }
}

pub(super) fn target_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    slot: usize,
    target: Target,
) -> Option<i32> {
    let operations = view.offer_effects(offer.id)?;
    if operations.len() > MAX_ADVICE_OPERATIONS {
        return None;
    }
    let mut modifier = ModifierEstimate::default();
    let mut known_value = 0i32;
    for (index, operation) in operations.iter().enumerate() {
        if operation.target_slot() != Some(slot) {
            continue;
        }
        match operation {
            Operation::ModifyTarget {
                modifier: grant,
                condition,
                ..
            } => {
                // A failed or unknown conditional bonus is not a failure of the
                // other, independently known effects in the same instruction list.
                if condition.is_none()
                    || view.conditional_effect_applies(offer.id, index, target) == Some(true)
                {
                    modifier.add(grant.power, grant.toughness, &grant.keywords);
                }
            }
            _ => {
                if definitely_harms_own(view, seat, target, operation) {
                    return None;
                }
                if let Some(value) = priority::score_effect(view, seat, offer, operation, target) {
                    known_value = known_value.saturating_add(value);
                }
            }
        }
    }
    let grant_value = match target {
        Target::Object { object } => battlefield_card(view, object)
            .filter(|card| card.controller == seat)
            .map_or(0, |card| modifier_value(view, seat, card, &modifier)),
        _ => 0,
    };
    let combined = known_value.saturating_add(grant_value);
    (combined > 0).then_some(combined)
}

fn definitely_harms_own(
    view: &Observation,
    seat: SeatId,
    target: Target,
    operation: &Operation,
) -> bool {
    if !matches!(
        operation,
        Operation::Damage { .. }
            | Operation::DamageAmount { .. }
            | Operation::Exile { .. }
            | Operation::ReturnToHand { .. }
            | Operation::Destroy { .. }
            | Operation::CounterStackTarget { .. }
    ) {
        return false;
    }
    match target {
        Target::Player { seat: player } => player == seat,
        Target::Object { object } => {
            battlefield_card(view, object).is_some_and(|card| card.controller == seat)
        }
        Target::Stack { stack } => view
            .stack
            .iter()
            .any(|item| item.id == stack && item.controller == seat),
    }
}

fn modifier_value(
    view: &Observation,
    seat: SeatId,
    card: &CardView,
    estimate: &ModifierEstimate,
) -> i32 {
    let gains = |keyword| estimate.keywords.contains(&keyword) && !card.keywords.contains(&keyword);
    if card
        .toughness
        .is_some_and(|toughness| toughness.saturating_add(estimate.toughness) <= 0)
    {
        return 0;
    }
    let target = Target::Object {
        object: card.reference,
    };
    let protection = view
        .stack_target_advice()
        .iter()
        .rev()
        .take(MAX_STACK_TARGETS)
        .any(|advice| {
            advice.target == target
                && advice.controller != seat
                && advice.operations.len() <= MAX_ADVICE_OPERATIONS
                && advice.operations.iter().any(|op| {
                    if op.target_slot() != Some(advice.operand) {
                        return false;
                    }
                    match op {
                        Operation::Destroy { .. }
                            if !card.keywords.contains(&Keyword::Indestructible) =>
                        {
                            gains(Keyword::Hexproof) || gains(Keyword::Indestructible)
                        }
                        Operation::Damage { amount, .. }
                            if !card.keywords.contains(&Keyword::Indestructible)
                                && card.toughness.is_some_and(|toughness| {
                                    i64::from(toughness) <= i64::from(*amount)
                                }) =>
                        {
                            gains(Keyword::Hexproof) || gains(Keyword::Indestructible)
                        }
                        Operation::ReturnToHand { .. } | Operation::Exile { .. } => {
                            gains(Keyword::Hexproof)
                        }
                        _ => false,
                    }
                })
        });
    let guard = if protection {
        105 + priority::card_value(card)
    } else {
        0
    };
    if view.turn.step != Step::DeclareBlockers {
        return guard;
    }
    let attacking = view
        .attacks
        .iter()
        .any(|attack| attack.attacker == card.reference);
    let blocking = view
        .blocks
        .iter()
        .any(|block| block.blocker == card.reference);
    if !attacking && !blocking {
        return guard;
    }
    let saves_in_combat = gains(Keyword::Indestructible) && under_combat_damage_threat(view, card);
    // Flying granted after blocks does not change those assignments. Only
    // present power/toughness, or a keyword relevant to this combat, are useful.
    let changes_combat = estimate.power > 0
        || (estimate.toughness > 0
            && (blocking
                || view
                    .blocks
                    .iter()
                    .any(|block| block.attacker == card.reference)))
        || (attacking && gains(Keyword::Trample))
        || gains(Keyword::Lifelink)
        || gains(Keyword::FirstStrike)
        || gains(Keyword::DoubleStrike)
        || gains(Keyword::Deathtouch)
        || saves_in_combat;
    if changes_combat {
        let stats = estimate.power.clamp(-12, 12) + estimate.toughness.clamp(-12, 12);
        return if protection {
            guard + stats.max(0) + 6 * i32::from(saves_in_combat)
        } else {
            (if saves_in_combat { 72 } else { 50 }) + priority::card_value(card) + stats
        };
    }
    guard
}

fn under_combat_damage_threat(view: &Observation, card: &CardView) -> bool {
    let Some(toughness) = card.toughness else {
        return false;
    };
    let mut damage = 0i64;
    for block in &view.blocks {
        let opponent = if block.attacker == card.reference {
            block.blocker
        } else if block.blocker == card.reference {
            block.attacker
        } else {
            continue;
        };
        if let Some(enemy) = battlefield_card(view, opponent)
            && enemy.controller != card.controller
            && let Some(power) = enemy.power.filter(|power| *power > 0)
        {
            if enemy.keywords.contains(&Keyword::Deathtouch) {
                return true;
            }
            damage = damage.saturating_add(i64::from(power));
        }
    }
    damage >= i64::from(toughness) && damage > 0
}

pub(super) fn unvalued_group_modifier(view: &Observation, offer: &Offer) -> bool {
    view.offer_effects(offer.id).is_some_and(|effects| {
        !effects.is_empty()
            && effects
                .iter()
                .all(|effect| matches!(effect, Operation::ModifySelection { .. }))
    })
}

/// Value only visible recipients of a proved group grant and actual hostile threats.
/// Outer None leaves ordinary cast valuation in charge.
pub(super) fn group_modifier_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
) -> Option<Option<i32>> {
    let mut operations = view.offer_effects(offer.id)?.iter().collect::<Vec<_>>();
    let mut group = false;
    let mut visited = 0;
    while let Some(operation) = operations.pop() {
        visited += 1;
        if visited > MAX_ADVICE_OPERATIONS {
            return Some(None);
        }
        match operation {
            Operation::ModifySelection { .. } => group = true,
            Operation::Sequence { body } => {
                if operations.len().saturating_add(body.len()) > MAX_ADVICE_OPERATIONS {
                    return Some(None);
                }
                operations.extend(body.iter());
            }
            _ => return None,
        }
    }
    if !group {
        return None;
    }

    let mut estimates = BTreeMap::<_, ModifierEstimate>::new();
    for grant in view
        .group_modifiers(offer.id)
        .iter()
        .take(super::MAX_OPTIONS)
    {
        estimates.entry(grant.reference).or_default().add(
            grant.power,
            grant.toughness,
            &grant.keywords,
        );
    }
    let mut value = 0i32;
    for (reference, estimate) in estimates {
        let Some(card) = battlefield_card(view, reference).filter(|card| card.controller == seat)
        else {
            continue;
        };
        let gains_indestructible = estimate.keywords.contains(&Keyword::Indestructible)
            && !card.keywords.contains(&Keyword::Indestructible);
        let saves_from_group_threat = gains_indestructible
            && view.group_threats().iter().any(|threat| {
                threat.reference == reference
                    && matches!(
                        threat.kind,
                        GroupThreatKind::Destroy | GroupThreatKind::LethalDamage
                    )
            });
        let individual = modifier_value(view, seat, card, &estimate);
        let grouped = if saves_from_group_threat {
            105 + priority::card_value(card)
        } else {
            0
        };
        value = value.saturating_add(individual.max(grouped));
    }
    Some((value > 0).then_some(value))
}
