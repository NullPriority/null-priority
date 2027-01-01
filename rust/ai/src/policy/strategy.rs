//! V8 choices derived from the acting observation. Offer ranking and
//! target choice use the same evaluator. Complex announcements still
//! belong to the payment and continuation planners.
use super::{
    Action, Assessment, CardType, CardView, ChoiceSlot, ChoiceValue, Keyword, Observation, Offer,
    SeatId, Target, battlefield_card, burn, interaction, paid_intent, priority,
};
use _np_rules_native::game::{
    actions::target_index, artifacts::Operation, scheduler::Step, view::EquipmentAdvice,
};

enum Intent<'a> {
    Damage,
    Equip(&'a EquipmentAdvice),
    Trick { instant: bool, draw: usize },
}

pub(super) struct Plan<'a> {
    view: &'a Observation,
    seat: SeatId,
    offer: &'a Offer,
    slot: &'a ChoiceSlot,
    intent: Intent<'a>,
    version: super::PolicyVersion,
}

pub(super) fn plan<'a>(
    view: &'a Observation,
    seat: SeatId,
    offer: &'a Offer,
    version: super::PolicyVersion,
) -> Option<Plan<'a>> {
    let effects = view.offer_effects(offer.id)?;
    if effects.is_empty() || effects.len() > 8 {
        return None;
    }
    let mut slots = offer
        .choices
        .iter()
        .filter(|s| target_index(&s.id).is_some());
    let slot = slots.next()?;
    if slot.min != 1
        || slot.max != 1
        || slots.next().is_some()
        || target_index(&slot.id) != Some(0)
        || paid_intent::requires_quote(offer)
        || paid_intent::requires_factorized_quote(offer)
        || paid_intent::nonprinted_route(offer)
    {
        return None;
    }
    let intent = match (&offer.action, effects) {
        (Action::Cast { .. }, [Operation::Damage { target: 0, .. }]) => Intent::Damage,
        (Action::Activate { .. }, [Operation::AttachSource { .. }]) => {
            Intent::Equip(view.equipment_advice(offer.id)?)
        }
        (Action::Cast { source, .. }, ops) => {
            let mut draw = 0usize;
            let mut modifies = false;
            for op in ops {
                match op {
                    Operation::ModifyTarget { target: 0, .. } => modifies = true,
                    Operation::Draw { amount } => draw = draw.checked_add(*amount as usize)?,
                    _ => return None,
                }
            }
            if !modifies {
                return None;
            }
            let instant = view
                .visible_card(*source)?
                .card_types
                .contains(&CardType::Instant);
            Intent::Trick { instant, draw }
        }
        _ => return None,
    };
    Some(Plan {
        view,
        seat,
        offer,
        slot,
        intent,
        version,
    })
}

/// A recognized tactical route can explicitly decline all options.
/// Delegation (None) is reserved for unrelated actions.
pub(super) fn rank(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    version: super::PolicyVersion,
) -> Option<Assessment> {
    let plan = plan(view, seat, offer, version)?;
    let best = plan
        .slot
        .options
        .iter()
        .filter_map(|v| match v {
            ChoiceValue::Target { target } => plan.evaluate(*target),
            _ => None,
        })
        .max_by_key(|(score, _)| *score);
    Some(match best {
        Some((score, reason)) => Assessment::strategic(Some(priority::strategic_price(
            view, seat, offer, reason, score,
        ))),
        None => Assessment::skip(match plan.intent {
            Intent::Damage => "hold_damage",
            Intent::Equip(_) => "retain_equipment",
            Intent::Trick { .. } => "hold_trick",
        }),
    })
}

fn has(card: &CardView, k: Keyword) -> bool {
    card.keywords.contains(&k)
}
fn available(card: &CardView) -> bool {
    !card.tapped
        && !card.phased_out()
        && !has(card, Keyword::Defender)
        && (card.controlled_since_turn_start || has(card, Keyword::Haste))
}

fn open_against(card: &CardView, flying: bool, enemy: &_np_rules_native::game::view::PlayerView) -> bool {
    let blockers = enemy
        .battlefield
        .iter()
        .filter(|b| {
            !b.tapped
                && !b.phased_out()
                && b.card_types.contains(&CardType::Creature)
                && (!(flying || has(card, Keyword::Flying))
                    || has(b, Keyword::Flying)
                    || has(b, Keyword::Reach))
        })
        .take(2)
        .count();
    blockers < 1 + usize::from(has(card, Keyword::Menace))
}

impl Plan<'_> {
    pub(super) fn evaluate(&self, target: Target) -> Option<(i32, &'static str)> {
        if let Intent::Damage = self.intent {
            if matches!(
                self.version,
                super::PolicyVersion::V10 | super::PolicyVersion::V11
            ) {
                return burn::initiative(self.view, self.seat, self.offer, target);
            }
            if self.version == super::PolicyVersion::V9 {
                return burn::pressure(self.view, self.seat, self.offer, target);
            }
            let points = burn::offer_score(self.view, self.seat, self.offer, 0, target)??;
            let reason = burn::reason(target, points);
            return Some((points, reason));
        }
        let Target::Object { object } = target else {
            return None;
        };
        let card = battlefield_card(self.view, object)?;
        if card.phased_out() {
            return None;
        }
        match &self.intent {
            Intent::Equip(advice) => self.equip(card, advice),
            Intent::Trick { instant, draw } => self.trick(card, *instant, *draw),
            Intent::Damage => None,
        }
    }

    fn equip(&self, card: &CardView, gear: &EquipmentAdvice) -> Option<(i32, &'static str)> {
        if self.view.turn.active != self.seat
            || card.controller != self.seat
            || gear.attached == Some(card.reference)
            || !self.view.stack.is_empty()
            || !matches!(
                self.view.turn.step,
                Step::PrecombatMain | Step::PostcombatMain
            )
            || gear.power < 0
            || gear.toughness < 0
        {
            return None;
        }
        let benefit = |carrier: &CardView, existing: bool| -> Option<(i32, Option<&'static str>)> {
            let power = carrier
                .power?
                .saturating_sub(if existing { gear.power } else { 0 })
                .clamp(0, 24);
            let attack = (power + gear.power.clamp(0, 24)).min(32);
            let grant = |k| gear.keywords.contains(&k) && (existing || !has(carrier, k));
            let haste = grant(Keyword::Haste) && !carrier.controlled_since_turn_start;
            let ready = (available(carrier)
                || haste && !carrier.tapped && !has(carrier, Keyword::Defender))
                && self.view.turn.step == Step::PrecombatMain;
            let hits = if has(carrier, Keyword::DoubleStrike) || grant(Keyword::DoubleStrike) {
                2
            } else {
                1
            };
            let mut score = gear.power.min(12) * hits * 3 + gear.toughness.min(12) * 2;
            if grant(Keyword::DoubleStrike) {
                score += power * 4;
            }
            if grant(Keyword::Flying) || grant(Keyword::Trample) {
                score += attack * 2;
            }
            if grant(Keyword::Hexproof) {
                score += 5 + power;
            }
            if grant(Keyword::Deathtouch) && attack > 0 {
                score += 8;
            }
            if grant(Keyword::Lifelink) {
                score += attack * hits * 2;
            }
            if grant(Keyword::Vigilance) || grant(Keyword::FirstStrike) {
                score += attack;
            }
            if grant(Keyword::Reach) {
                score += 2;
            }
            if score > 0 && (has(carrier, Keyword::Flying) || has(carrier, Keyword::Menace)) {
                score += 4;
            }
            if ready && haste {
                score += attack * hits * 3;
            }
            let mut reason = None;
            if ready && score > 0 {
                score += 3;
                if self
                    .open_lane(carrier, grant(Keyword::Flying), attack * hits)
                    .1
                {
                    score += 70;
                } else if gear.power > 0
                    || haste
                    || grant(Keyword::DoubleStrike)
                    || grant(Keyword::Flying)
                {
                    // Never assign commander damage to a different carrier
                    // or count damage from a noncombat trigger.
                    let hit = attack * hits;
                    if hit > 0 && !self.view.commander_remaining().is_empty() {
                        let best = self
                            .view
                            .players
                            .iter()
                            .filter(|enemy| enemy.seat != self.seat && !enemy.eliminated)
                            .filter_map(|enemy| {
                                let left = *self
                                    .view
                                    .commander_remaining()
                                    .get(&(carrier.reference, enemy.seat))?;
                                if left as i64 >= i64::from(enemy.life)
                                    || !open_against(carrier, grant(Keyword::Flying), enemy)
                                {
                                    return None;
                                }
                                Some(i64::from(left))
                            })
                            .min();
                        if let Some(left) = best {
                            if i64::from(hit) >= left {
                                score += 70;
                                reason = Some("equip_commander_lethal");
                            } else if 2 * i64::from(hit) >= left {
                                score += 10;
                                reason = Some("equip_commander_pressure");
                            }
                        }
                    }
                }
            } else if carrier.tapped {
                score /= 2;
            }
            Some((score, reason))
        };
        let (opportunity, reason) = benefit(card, false)?;
        let displaced = match gear.attached {
            Some(id) => {
                let old = battlefield_card(self.view, id)?;
                if old.controller == self.seat {
                    benefit(old, true)?.0
                } else {
                    0
                }
            }
            None => 0,
        };
        let gain = opportunity - displaced;
        if gain < if gear.attached.is_some() { 9 } else { 3 } {
            return None;
        }
        let base = if self.view.turn.step == Step::PrecombatMain {
            49
        } else {
            23
        };
        Some((
            base + gain,
            reason.unwrap_or(if gear.attached.is_some() {
                "improve_carrier"
            } else {
                "equip_carrier"
            }),
        ))
    }

    /// Public estimate only. The engine retains authority over legal blocks.
    fn open_lane(&self, card: &CardView, flying: bool, damage: i32) -> (bool, bool) {
        let mut open = false;
        for enemy in self
            .view
            .players
            .iter()
            .filter(|p| p.seat != self.seat && !p.eliminated)
        {
            if open_against(card, flying, enemy) {
                open = true;
                if damage >= enemy.life && damage > 0 {
                    return (true, true);
                }
            }
        }
        (open, false)
    }

    fn trick(&self, card: &CardView, instant: bool, draw: usize) -> Option<(i32, &'static str)> {
        let view = self.view;
        let target = Target::Object {
            object: card.reference,
        };
        let mut p = 0i32;
        let mut t = 0i32;
        let mut keywords = Vec::new();
        for (i, op) in view.offer_effects(self.offer.id)?.iter().enumerate() {
            if let Operation::ModifyTarget {
                modifier,
                condition,
                ..
            } = op
            {
                if condition.is_some()
                    && view.conditional_effect_applies(self.offer.id, i, target) != Some(true)
                {
                    continue;
                }
                p = p.saturating_add(modifier.power);
                t = t.saturating_add(modifier.toughness);
                keywords.extend_from_slice(&modifier.keywords);
            }
        }
        let grants = |k| keywords.contains(&k) && !has(card, k);
        let life = card
            .toughness?
            .saturating_sub(i32::try_from(card.marked_damage).ok()?);
        let power = card.power?.clamp(0, 64);
        let me = view.player(self.seat)?;
        if draw > 0 && me.library_count <= draw {
            return None;
        }
        let combat = view.turn.step == Step::DeclareBlockers;
        let attack = view.attacks.iter().find(|a| a.attacker == card.reference);
        let block = view.blocks.iter().find(|b| b.blocker == card.reference);
        let empty = view.stack.is_empty();
        if card.controller != self.seat {
            if !empty {
                return None;
            }
            if t < 0
                && (t.saturating_add(card.toughness?) <= 0
                    || !has(card, Keyword::Indestructible) && life.saturating_add(t) <= 0)
            {
                return Some((65 + priority::card_value(card), "reduce_toughness"));
            }
            if combat
                && p < 0
                && attack.is_some_and(|a| a.defender == self.seat && a.permanent.is_none())
                && (power >= me.life || view.blocks.iter().any(|b| b.attacker == card.reference))
            {
                return Some((65 + power.min(p.saturating_neg()), "blunt_attack"));
            }
            return None;
        }
        if life.saturating_add(t) <= 0 || p < 0 {
            return None;
        }
        if let Some(value) = interaction::target_score(view, self.seat, self.offer, 0, target) {
            if value >= 100 {
                return Some((value, "protect_in_response"));
            }
        }
        if !empty {
            return None;
        }
        let ready = available(card);
        let haste =
            grants(Keyword::Haste) && !card.tapped && !has(card, Keyword::Defender) && !ready;
        let can_attack = ready || haste;
        let boosted = power.saturating_add(p).clamp(0, 128);
        let hits = if grants(Keyword::DoubleStrike) || has(card, Keyword::DoubleStrike) {
            2
        } else {
            1
        };
        if view.turn.active == self.seat
            && matches!(view.turn.step, Step::PrecombatMain | Step::BeginningCombat)
        {
            if can_attack && boosted > 0 {
                let evade = grants(Keyword::Flying);
                let (open, lethal) = self.open_lane(card, evade, boosted * hits);
                if (haste || !instant || evade && !self.open_lane(card, false, power).0) && open {
                    let score = if lethal {
                        140
                    } else if haste {
                        68
                    } else {
                        49
                    };
                    return Some((
                        score + boosted * hits,
                        if haste {
                            "enable_attack"
                        } else {
                            "precombat_pressure"
                        },
                    ));
                }
            }
            // A draw cantrip may still replace itself on a friendly permanent.
            if draw > 0 && !haste && !card.tapped && view.turn.step == Step::BeginningCombat {
                return Some((25 + power, "replace_trick"));
            }
        }
        if combat && (attack.is_some() || block.is_some()) {
            let old = interaction::target_score(view, self.seat, self.offer, 0, target)?;
            let unblocked =
                attack.is_some() && !view.blocks.iter().any(|b| b.attacker == card.reference);
            if unblocked && p <= 0 && !grants(Keyword::DoubleStrike) && !grants(Keyword::Lifelink) {
                return None;
            }
            return Some((
                old + if unblocked { boosted * hits } else { 0 },
                "combat_swing",
            ));
        }
        None
    }
}
