//! Optional combat heuristics over visible battlefield facts and issued choices.
//! Estimates guide selection only. The regular command path owns legality.

mod attack;
mod defense;
pub(super) use attack::plan_attack;
pub(super) use defense::plan_blocks;

use super::{
    CardType, CardView, ChoiceInput, ChoiceSlot, ChoiceValue, DecisionDetail, Keyword, Observation,
    Offer, SeatId, Selection, choice_object, choice_player, combat_status, declaration_slot_id,
    priority,
};
use std::cmp::Reverse;
use std::collections::BTreeMap;

// Infect uses the stock poison limit. V18 obtains the separate commander
// damage threshold from public combat information during declarations.
const POISON_LIMIT: i64 = 10;

fn remaining_toughness(card: &CardView) -> i64 {
    (i64::from(card.toughness.unwrap_or(0)) - i64::from(combat_status(card).1)).max(0)
}

fn power(card: &CardView) -> i64 {
    i64::from(card.power.unwrap_or(0).max(0))
}

fn damage(card: &CardView) -> i64 {
    power(card)
        * if card.keywords.contains(&Keyword::DoubleStrike) {
            2
        } else {
            1
        }
}

fn early_hit(card: &CardView) -> bool {
    card.keywords.contains(&Keyword::FirstStrike) || card.keywords.contains(&Keyword::DoubleStrike)
}

/// Estimate a single pair's exchange, including the possibility that the
/// normal damage step never happens for one of the creatures.
fn lethal(source: &CardView, victim: &CardView, amount: i64) -> bool {
    let counters =
        source.keywords.contains(&Keyword::Wither) || source.keywords.contains(&Keyword::Infect);
    if victim.keywords.contains(&Keyword::Indestructible) {
        return counters && amount >= i64::from(victim.toughness.unwrap_or(0).max(1));
    }
    amount > 0
        && (amount >= remaining_toughness(victim) || source.keywords.contains(&Keyword::Deathtouch))
}

fn wins_exchange(source: &CardView, victim: &CardView) -> bool {
    let dies_early = early_hit(victim) && lethal(victim, source, power(victim));
    let amount = if dies_early {
        if early_hit(source) { power(source) } else { 0 }
    } else {
        damage(source)
    };
    lethal(source, victim, amount)
}

/// Forecast likely opposition before declarations from public characteristics.
/// Do not invent hidden blocker choices or use these estimates for legality.
fn intercepts(attacker: &CardView, blocker: &CardView) -> bool {
    let a = &attacker.keywords;
    let b = &blocker.keywords;
    !blocker.tapped
        && !combat_status(blocker).0
        && blocker.card_types.contains(&CardType::Creature)
        && !b.contains(&Keyword::Decayed)
        && (!a.contains(&Keyword::Flying)
            || b.contains(&Keyword::Flying)
            || b.contains(&Keyword::Reach))
        && a.contains(&Keyword::Shadow) == b.contains(&Keyword::Shadow)
        && (!a.contains(&Keyword::Horsemanship) || b.contains(&Keyword::Horsemanship))
        && (!a.contains(&Keyword::Skulk) || blocker.power <= attacker.power)
}

struct Lane {
    candidate: usize,
    seat: SeatId,
    score: i64,
    reason: &'static str,
}

fn lane_score(
    attacker: &CardView,
    battlefield: &[CardView],
    distance: i64,
    can_hold: bool,
) -> (i64, &'static str) {
    let mut count = 0;
    let mut bad_exchange = false;
    let mut absorbed = 0_i64;
    for card in battlefield.iter().filter(|card| intercepts(attacker, card)) {
        count += 1;
        absorbed = absorbed.saturating_add(absorption(attacker, card));
        bad_exchange |= wins_exchange(card, attacker) && !wins_exchange(attacker, card);
    }
    let open = count
        < if attacker.keywords.contains(&Keyword::Menace) {
            2
        } else {
            1
        };
    let connecting = if open {
        damage(attacker)
    } else {
        (damage(attacker) - absorbed).max(0)
    };
    // Rank estimates in disjoint tiers, then prefer lower remaining life
    // or fewer additional poison counters. Seat resolves exact ties.
    let pressure = 10_000 - distance.clamp(0, 10_000);
    if connecting >= distance && connecting > 0 {
        if open {
            (60_000 + pressure, "open_lethal")
        } else {
            (50_000 + pressure, "trample_lethal")
        }
    } else if open {
        (40_000 + pressure, "open_lane")
    } else if connecting > 0 {
        (30_000 + pressure, "trample_pressure")
    } else if bad_exchange && can_hold {
        (-20_000 + pressure, "losing_attack")
    } else if bad_exchange {
        (1 + pressure, "unfavorable_block")
    } else {
        (15_000 + pressure, "contested_lane")
    }
}

/// Consider holding back only on a lone, optional declaration. Independent
/// estimates cannot tell which of several attackers will draw a shared block.
pub(super) fn open_attack(
    view: &Observation,
    seat: SeatId,
    attacker: &CardView,
    slot: &ChoiceSlot,
    slot_index: usize,
    details: Option<&mut Vec<DecisionDetail>>,
) -> Option<Vec<ChoiceValue>> {
    let can_hold = slot.min == 0
        && view.decision.as_ref()?.offers.iter().any(|offer| {
            matches!(offer.action, super::Action::DeclareAttackers)
                && offer.choices.len() == 1
                && offer.choices[0].id == slot.id
        });
    let mut lanes = Vec::new();
    for (candidate, option) in slot.options.iter().enumerate() {
        let Some(opponent) = choice_player(option).and_then(|id| view.player(id)) else {
            continue;
        };
        if opponent.seat == seat || opponent.eliminated {
            continue;
        }
        let distance = if attacker.keywords.contains(&Keyword::Infect) {
            POISON_LIMIT - i64::from(opponent.poison)
        } else {
            i64::from(opponent.life)
        };
        let (score, reason) = lane_score(attacker, &opponent.battlefield, distance, can_hold);
        lanes.push(Lane {
            candidate,
            seat: opponent.seat,
            score,
            reason,
        });
    }
    let best = lanes.iter().max_by_key(|l| (l.score, Reverse(l.seat)))?;
    let selected = (best.score >= 0).then_some(best.candidate);
    if let Some(log) = details {
        log.extend(lanes.iter().map(|l| {
            DecisionDetail::new(
                "attack_lane",
                l.candidate,
                l.score,
                selected == Some(l.candidate),
                l.reason,
            )
            .in_slot(slot_index)
        }));
    }
    Some(
        selected
            .into_iter()
            .map(|i| slot.options[i].clone())
            .collect(),
    )
}

/// Even an indestructible blocker only absorbs lethal assignment in this estimate.
fn absorption(attacker: &CardView, blocker: &CardView) -> i64 {
    if !attacker.keywords.contains(&Keyword::Trample)
        || early_hit(blocker) && !early_hit(attacker) && lethal(blocker, attacker, power(blocker))
    {
        damage(attacker)
    } else if attacker.keywords.contains(&Keyword::Deathtouch) {
        1
    } else {
        remaining_toughness(blocker)
    }
}

struct BlockOption {
    slot: usize,
    candidate: usize,
    absorbed: i64,
    survives: bool,
    trades_up: bool,
    value: i32,
    flexibility: usize,
}

impl BlockOption {
    fn assess(&self, emergency: bool) -> (i64, &'static str) {
        // One point of prevented damage outweighs all tiebreaks combined.
        // The policy caps card_value at 44 and issued options at 65,536.
        let score = self.absorbed * 1_000_000
            + i64::from(self.survives) * 400_000
            + i64::from(self.trades_up) * 200_000
            - i64::from(self.value) * 1000
            - self.flexibility.min(999) as i64;
        if self.absorbed == 0 {
            (0, "no_prevention")
        } else if self.survives {
            (score, "safe_block")
        } else if self.trades_up {
            (score, "profitable_exchange")
        } else if emergency {
            (score, "prevent_lethal")
        } else {
            (-i64::from(self.value) - 1, "losing_block")
        }
    }
}

struct Threat {
    poison: bool,
    hits: i64,
    menace: bool,
    blocks: Vec<BlockOption>,
}

impl Threat {
    /// Take one blocker per attacker, except a clear two-member menace pair.
    /// Higher minimums and blocker capacity are not exposed by the offer.
    fn intercept(
        &mut self,
        deficit: i64,
        assigned: &mut [Option<usize>],
        details: Option<&mut Vec<DecisionDetail>>,
    ) -> i64 {
        let emergency = deficit >= 0;
        let needed = if self.menace { 2 } else { 1 };
        let ambiguous = self.menace && self.blocks.len() != 2;
        self.blocks
            .sort_by_key(|edge| Reverse(edge.assess(emergency).0));
        let mut saved = 0;
        let mut taken = 0;
        let mut log = details;
        let ready = !ambiguous
            && self
                .blocks
                .iter()
                .filter(|edge| assigned[edge.slot].is_none() && edge.assess(emergency).0 > 0)
                .take(needed)
                .count()
                == needed;
        for edge in &self.blocks {
            let (score, mut reason) = edge.assess(emergency);
            let available = assigned[edge.slot].is_none();
            let selected = available && ready && taken < needed && score > 0;
            if selected {
                assigned[edge.slot] = Some(edge.candidate);
                saved += edge.absorbed;
                taken += 1;
            } else if !available {
                reason = "already_assigned";
            } else if self.menace && !ready {
                reason = "no_clear_menace_pair";
            }
            if let Some(log) = log.as_deref_mut() {
                log.push(
                    DecisionDetail::new("block_pair", edge.candidate, score, selected, reason)
                        .in_slot(edge.slot),
                );
            }
        }
        saved.min(self.hits)
    }
}

/// Greedy matching over the issued blocker edges. Treat damage and poison
/// separately. Preserve V6 fallback for bands, taxes and non-player attacks.
pub(super) fn prevent_lethal(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    mut details: Option<&mut Vec<DecisionDetail>>,
) -> Option<Selection> {
    let defender = view.player(seat)?;
    let mut deficits = [
        -i64::from(defender.life),
        i64::from(defender.poison) - POISON_LIMIT,
    ];
    let battlefield: BTreeMap<_, _> = view
        .players
        .iter()
        .flat_map(|p| &p.battlefield)
        .map(|card| (card.reference, card))
        .collect();
    let mut threats = BTreeMap::new();
    for attack in view.attacks.iter().filter(|a| a.defender == seat) {
        if attack.permanent.is_some() {
            return None;
        }
        let card = *battlefield.get(&attack.attacker)?;
        let poison = card.keywords.contains(&Keyword::Infect);
        let hits = damage(card);
        deficits[usize::from(poison)] += hits;
        threats.insert(
            attack.attacker,
            Threat {
                poison,
                hits,
                menace: card.keywords.contains(&Keyword::Menace),
                blocks: Vec::new(),
            },
        );
    }
    let available: BTreeMap<_, _> = defender
        .battlefield
        .iter()
        .map(|card| (declaration_slot_id(card.reference), card))
        .collect();
    for (index, slot) in offer.choices.iter().enumerate() {
        if slot.min != 0 || slot.max != 1 {
            return None;
        }
        let blocker = *available.get(&slot.id)?;
        let value = priority::card_value(blocker);
        for (candidate, option) in slot.options.iter().enumerate() {
            let target = choice_object(option)?;
            let attacker = *battlefield.get(&target)?;
            let threat = threats.get_mut(&target)?;
            threat.blocks.push(BlockOption {
                slot: index,
                candidate,
                absorbed: absorption(attacker, blocker).min(threat.hits),
                survives: !wins_exchange(attacker, blocker),
                trades_up: wins_exchange(blocker, attacker)
                    && priority::card_value(attacker) >= value,
                value,
                flexibility: slot.options.len(),
            });
        }
    }

    let mut ordered: Vec<_> = threats.into_values().collect();
    // Resolve lethal lines first. A trampler with high printed power can
    // prevent less damage per blocker than a smaller, ordinary attacker.
    ordered.sort_by_key(|t| {
        let prevention = t.blocks.iter().map(|b| b.absorbed).max().unwrap_or(0);
        (
            deficits[usize::from(t.poison)] < 0,
            Reverse(prevention),
            t.blocks.len(),
            Reverse(t.hits),
        )
    });
    let mut assigned = vec![None; offer.choices.len()];
    for mut threat in ordered {
        let deficit = &mut deficits[usize::from(threat.poison)];
        *deficit -= threat.intercept(*deficit, &mut assigned, details.as_deref_mut());
    }
    let choices = offer
        .choices
        .iter()
        .zip(assigned)
        .filter_map(|(slot, selected)| {
            Some(ChoiceInput {
                slot: slot.id.clone(),
                values: vec![slot.options[selected?].clone()],
            })
        })
        .collect();
    Some(Selection { choices })
}
