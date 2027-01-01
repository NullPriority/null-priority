//! Joint attack planning over the acting seat's issued player lanes.
//! Combat remains approximate. The scheduler validates the final declaration.
use super::{
    BTreeMap, CardType, CardView, ChoiceInput, DecisionDetail, Keyword, Observation, Offer,
    POISON_LIMIT, Reverse, SeatId, Selection, absorption, choice_player, combat_status, damage,
    declaration_slot_id, intercepts, lane_score, priority, wins_exchange,
};
use _np_rules_native::game::view::PlayerView;
use std::collections::BTreeSet;

/// Leave large token swarms on the linear per-lane strategy. Bound the number
/// of attacker/blocker pairs examined by the more expensive joint estimate.
const MAX_ATTACKERS: usize = 64;
const MAX_PAIRS: usize = 16_384;

struct Route {
    candidate: usize,
    defender: SeatId,
    score: i64,
    reason: &'static str,
    /// Maximum damage stopped by opponents' current visible blockers.
    stopped: i64,
    /// Includes unconditional attack triggers and visible damage additions.
    hits: i64,
    commander_finish: bool,
}

struct Attacker<'a> {
    card: &'a CardView,
    lanes: Vec<Route>,
    aim: Option<usize>,
    committed: bool,
}

fn distance(player: &PlayerView, infect: bool) -> i64 {
    if infect {
        POISON_LIMIT - i64::from(player.poison)
    } else {
        i64::from(player.life)
    }
}

fn potential_attacker(card: &CardView) -> bool {
    // Opponents get a normal untap step. No assumption about hidden haste
    // threats or possible extra turns can be justified here.
    card.card_types.contains(&CardType::Creature)
        && !combat_status(card).0
        && !card.keywords.contains(&Keyword::Defender)
        && damage(card) > 0
}

fn danger(player: &PlayerView) -> i64 {
    player
        .battlefield
        .iter()
        .filter(|c| potential_attacker(c))
        .map(damage)
        .sum()
}

struct Strike {
    seat: SeatId,
    assignments: Vec<(usize, usize)>,
    threat: i64,
}

fn lethal(attackers: &[Attacker<'_>], player: &PlayerView, infect: bool) -> Option<Strike> {
    let needed = distance(player, infect);
    let mut available = Vec::new();
    for (index, a) in attackers.iter().enumerate() {
        if a.committed
            || a.lanes.iter().all(|lane| lane.hits == 0)
            || a.card.keywords.contains(&Keyword::Infect) != infect
        {
            continue;
        }
        let Some(lane) = a.lanes.iter().find(|lane| lane.defender == player.seat) else {
            continue;
        };
        if lane.commander_finish {
            return Some(Strike {
                seat: player.seat,
                assignments: vec![(index, lane.candidate)],
                threat: danger(player),
            });
        }
        available.push((index, lane));
    }
    // Unblocked damage first. Keep expensive trades out of a kill that
    // cheaper, evasive creatures could finish by themselves.
    available.sort_by_key(|(index, lane)| {
        let card = attackers[*index].card;
        let through = lane.hits - lane.stopped;
        (
            Reverse(through.min(needed)),
            (through - needed).max(0),
            Reverse(lane.hits),
            priority::card_value(card),
        )
    });
    let mut defenders = BTreeSet::new();
    let mut stops = Vec::new();
    let mut assignments = Vec::new();
    let mut hits = 0;
    for (index, lane) in available {
        let card = attackers[index].card;
        hits += lane.hits;
        assignments.push((index, lane.candidate));
        if lane.stopped > 0 {
            defenders.extend(
                player
                    .battlefield
                    .iter()
                    .filter(|c| intercepts(card, c))
                    .map(|c| c.reference),
            );
            stops.push(lane.stopped);
            stops.sort_unstable_by_key(|n| Reverse(*n));
        }
        // Each blocker can ordinarily stop only one attacker. Subtract
        // the largest possible interceptions, deliberately overestimating
        // defense where menace needs pairs or assignments conflict.
        let stopped: i64 = stops.iter().take(defenders.len()).sum();
        if hits - stopped >= needed {
            return Some(Strike {
                seat: player.seat,
                assignments,
                threat: danger(player),
            });
        }
    }
    None
}

fn allocate_kills(attackers: &mut [Attacker<'_>], opponents: &[&PlayerView]) -> BTreeSet<SeatId> {
    let mut covered = BTreeSet::new();
    for _ in 0..opponents.len() {
        let best = opponents
            .iter()
            .filter(|p| !covered.contains(&p.seat))
            .flat_map(|p| [lethal(attackers, p, false), lethal(attackers, p, true)])
            .flatten()
            .min_by_key(|s| (s.assignments.len(), Reverse(s.threat), s.seat));
        let Some(strike) = best else {
            break;
        };
        covered.insert(strike.seat);
        for (index, candidate) in strike.assignments {
            let a = &mut attackers[index];
            a.aim = Some(candidate);
            a.committed = true;
            for lane in &mut a.lanes {
                if lane.candidate == candidate {
                    lane.score += 100_000;
                    lane.reason = if lane.commander_finish {
                        "commander_lethal"
                    } else {
                        "coordinated_lethal"
                    };
                }
            }
        }
    }
    covered
}

/// Compare likely exposure to each opponent's next combat. This modifies
/// preferences within a lane tier. Never turn a losing attack into a positive
/// one, or overrule the coordinated finish already selected.
fn price_pressure(
    attackers: &mut [Attacker<'_>],
    me: &PlayerView,
    opponents: &[&PlayerView],
    covered: &BTreeSet<SeatId>,
) {
    let mut exposure = BTreeMap::new();
    for p in opponents.iter().filter(|p| !covered.contains(&p.seat)) {
        let mut likely = 0i64;
        let mut total = 0i64;
        for source in p.battlefield.iter().filter(|c| potential_attacker(c)) {
            let required = 1 + usize::from(source.keywords.contains(&Keyword::Menace));
            let interceptors = me
                .battlefield
                .iter()
                .filter(|guard| intercepts(source, guard))
                .take(required)
                .count();
            let hit = damage(source).min(20);
            total += hit;
            if interceptors < required {
                likely += hit;
            }
        }
        // An immediate, unopposed lethal threat matters more than a small
        // difference in opponents' life totals. Neutral boards retain V8 order.
        let emergency = likely >= i64::from(me.life) && likely > 0;
        let pressure = (total / 2 + likely + 12 * i64::from(emergency)).min(32);
        exposure.insert(p.seat, pressure);
    }
    let low = exposure.values().copied().min().unwrap_or(0);
    for a in attackers.iter_mut().filter(|a| !a.committed) {
        for lane in a.lanes.iter_mut().filter(|l| l.score > 0) {
            let Some(&risk) = exposure.get(&lane.defender) else {
                continue;
            };
            let delta = risk - low;
            if delta >= 4 {
                lane.score += delta;
                if lane.reason == "open_lane" {
                    lane.reason = "pressure_open_lane";
                }
                if lane.reason == "contested_lane" {
                    lane.reason = "pressure_contested_lane";
                }
            }
        }
    }
}

fn reserve(attackers: &mut [Attacker<'_>], me: &PlayerView, opponent: &PlayerView) {
    let mut threats: Vec<_> = opponent
        .battlefield
        .iter()
        .filter(|c| potential_attacker(c))
        .collect();
    let mut short = [-distance(me, false), -distance(me, true)];
    for c in &threats {
        short[usize::from(c.keywords.contains(&Keyword::Infect))] += damage(c);
    }
    if short.iter().all(|v| *v < 0) {
        return;
    }
    let active: BTreeMap<_, _> = attackers
        .iter()
        .enumerate()
        .filter(|(_, a)| a.aim.is_some() && !a.card.keywords.contains(&Keyword::Vigilance))
        .map(|(i, a)| (a.card.reference, i))
        .collect();
    let mut guards: Vec<_> = me
        .battlefield
        .iter()
        .filter(|c| c.card_types.contains(&CardType::Creature) && !c.tapped)
        .filter_map(|c| {
            let slot = active.get(&c.reference).copied();
            if slot.is_some_and(|i| attackers[i].committed) {
                return None;
            }
            Some((c, slot))
        })
        .collect();
    // Spend already-available defenders before withholding an attacker.
    // Do not reserve a creature unable to block the actual threat.
    threats.sort_by_key(|c| {
        (
            Reverse(damage(c)),
            guards.iter().filter(|(g, _)| intercepts(c, g)).count(),
        )
    });
    let mut needed = Vec::new();
    for threat in threats {
        let poison = threat.keywords.contains(&Keyword::Infect);
        let deficit = &mut short[usize::from(poison)];
        if *deficit < 0 {
            continue;
        }
        let count = if threat.keywords.contains(&Keyword::Menace) {
            2
        } else {
            1
        };
        let mut options: Vec<_> = guards
            .iter()
            .enumerate()
            .filter(|(_, (c, _))| intercepts(threat, c))
            .collect();
        if options.len() < count {
            continue;
        }
        options.sort_by_key(|(_, (c, slot))| {
            (
                slot.is_some(),
                Reverse(absorption(threat, c).min(damage(threat))),
                wins_exchange(threat, c),
                priority::card_value(c),
            )
        });
        let mut saved = 0;
        let mut consumed = Vec::new();
        for (index, (card, slot)) in options.into_iter().take(count) {
            saved += absorption(threat, card);
            consumed.push(index);
            if let Some(i) = slot {
                needed.push((*i, poison));
            }
        }
        consumed.sort_unstable_by_key(|i| Reverse(*i));
        for i in consumed {
            guards.swap_remove(i);
        }
        *deficit -= saved.min(damage(threat));
    }
    // Do not give up pressure when standing back cannot avert the lethal
    // swing, e.g. if the only threats are fliers we cannot block.
    if short.iter().any(|v| *v >= 0) {
        return;
    }
    for (i, poison) in needed {
        let a = &mut attackers[i];
        a.aim = None;
        for lane in &mut a.lanes {
            if lane.score >= 0 {
                lane.score = -1;
                lane.reason = if poison {
                    "hold_against_infect"
                } else {
                    "hold_against_lethal"
                };
            }
        }
    }
}

/// Reserve a useful flying/reach blocker when opponents can race us in
/// the air. Never break a coordinated kill or hold a vigilance attacker.
fn guard_air(
    attackers: &mut [Attacker<'_>],
    me: &PlayerView,
    opponents: &[&PlayerView],
    covered: &BTreeSet<SeatId>,
) {
    let mut best: Option<(i64, usize)> = None;
    for player in opponents.iter().filter(|p| !covered.contains(&p.seat)) {
        let air = player.battlefield.iter().filter(|c| {
            potential_attacker(c)
                && c.keywords.contains(&Keyword::Flying)
                && !c.keywords.contains(&Keyword::Menace)
        });
        let power = air.clone().map(damage).sum::<i64>();
        if power == 0 || power.saturating_mul(3) < i64::from(me.life) {
            continue;
        }
        for threat in air {
            // An existing untapped defender can already cover this line.
            if me.battlefield.iter().any(|g| {
                intercepts(threat, g)
                    && (g.keywords.contains(&Keyword::Vigilance)
                        || !attackers
                            .iter()
                            .any(|a| a.card.reference == g.reference && a.aim.is_some()))
                    && absorption(threat, g) > 0
                    && (wins_exchange(g, threat) || !wins_exchange(threat, g))
            }) {
                continue;
            }
            for (index, attacker) in attackers.iter().enumerate() {
                let guard = attacker.card;
                if attacker.aim.is_none()
                    || attacker.committed
                    || guard.keywords.contains(&Keyword::Vigilance)
                    || !intercepts(threat, guard)
                {
                    continue;
                }
                let saved = absorption(threat, guard).min(damage(threat));
                let trade = wins_exchange(guard, threat);
                let safe = !wins_exchange(threat, guard);
                if saved <= 0 || (!trade && !safe && power < i64::from(me.life)) {
                    continue;
                }
                let cost = damage(guard)
                    * if guard.keywords.contains(&Keyword::Lifelink) {
                        2
                    } else {
                        1
                    };
                let utility = saved * 2 + i64::from(trade) * 3 + i64::from(safe) * 2 - cost;
                if utility > 0 && best.is_none_or(|(v, _)| v < utility) {
                    best = Some((utility, index));
                }
            }
        }
    }
    if let Some((_, index)) = best {
        let attacker = &mut attackers[index];
        attacker.aim = None;
        for lane in &mut attacker.lanes {
            if lane.score >= 0 {
                lane.score = -1;
                lane.reason = "reserve_air_defense";
            }
        }
    }
}

/// Handle only simple optional attacks. Mandatory constraints, band
/// selection, explicit taxes and attacks against permanents stay on their
/// existing path. No changes to the V7 planner or the authoritative offers.
pub(in crate::policy) fn plan_attack(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    version: super::super::PolicyVersion,
    details: Option<&mut Vec<DecisionDetail>>,
) -> Option<Selection> {
    let count = offer.choices.len();
    if count == 0
        || count > MAX_ATTACKERS
        || !view.attack_bands().is_empty()
        || !matches!(offer.action, super::super::Action::DeclareAttackers)
        || offer
            .choices
            .iter()
            .any(|s| s.min != 0 || s.max != 1 || s.options.is_empty())
    {
        return None;
    }
    let me = view.player(seat)?;
    let opponents: Vec<_> = view
        .players
        .iter()
        .filter(|p| p.seat != seat && !p.eliminated)
        .collect();
    let boards: usize = view.players.iter().map(|p| p.battlefield.len()).sum();
    if boards.saturating_mul(boards) > MAX_PAIRS {
        return None;
    }
    let sources: BTreeMap<_, _> = me
        .battlefield
        .iter()
        .map(|c| (declaration_slot_id(c.reference), c))
        .collect();
    let mut attackers = Vec::with_capacity(count);
    for slot in &offer.choices {
        let card = *sources.get(&slot.id)?;
        let mut lanes = Vec::new();
        for (candidate, choice) in slot.options.iter().enumerate() {
            let target = view.player(choice_player(choice)?)?;
            if target.seat == seat || target.eliminated {
                return None;
            }
            let dist = distance(target, card.keywords.contains(&Keyword::Infect));
            let (mut score, mut reason) = lane_score(card, &target.battlefield, dist, true);
            let blocked = target.battlefield.iter().filter(|c| intercepts(card, c));
            let stopped = if matches!(reason, "open_lane" | "open_lethal") {
                0
            } else {
                blocked
                    .map(|c| absorption(card, c))
                    .sum::<i64>()
                    .min(damage(card))
            };
            let (bonus, direct) = view
                .attack_estimates()
                .get(&card.reference)
                .copied()
                .unwrap_or_default();
            let poison = card.keywords.contains(&Keyword::Infect);
            // A damage replacement requires positive combat damage. Keep
            // trigger damage separate from the infect race, and never assume
            // the extra damage on a potentially blocked swing.
            let hit_bonus = if stopped == 0 && damage(card) > 0 {
                bonus
                    * if card.keywords.contains(&Keyword::DoubleStrike) {
                        2
                    } else {
                        1
                    }
            } else {
                0
            };
            let hits = damage(card) + hit_bonus + if poison { 0 } else { direct };
            if hits == 0 {
                (score, reason) = (-1, "no_combat_power");
            } else if direct > 0 && score < 0 && !poison && direct >= 3 && dist <= direct * 2 {
                (score, reason) = (15_000 + direct, "attack_trigger_pressure");
            }
            // Damage from a triggered ability is not combat damage. Only
            // project an unblocked hit, never a speculative trample assignment.
            let mut commander_finish = false;
            if stopped == 0
                && matches!(reason, "open_lane" | "open_lethal")
                && let Some(&remaining) =
                    view.commander_remaining().get(&(card.reference, target.seat))
            {
                let combat = damage(card) + hit_bonus;
                commander_finish = combat > 0 && combat >= i64::from(remaining);
                // Preserve V18 for comparison. Pricing a nonlethal commander
                // against an untouched 21-point threshold made a fresh
                // player look as attractive as a damaged one. V19 retains
                // the ordinary life ordering until a real finish is in reach.
                if version == super::super::PolicyVersion::V18
                    && !poison
                    && !commander_finish
                    && score > 0
                    && i64::from(remaining) < dist
                {
                    score += dist.clamp(0, 10_000) - i64::from(remaining).min(10_000);
                    reason = "commander_pressure";
                }
            }
            lanes.push(Route {
                commander_finish,
                hits,
                candidate,
                defender: target.seat,
                score,
                reason,
                stopped,
            });
        }
        attackers.push(Attacker {
            card,
            lanes,
            aim: None,
            committed: false,
        });
    }
    let covered = allocate_kills(&mut attackers, &opponents);
    if version == super::super::PolicyVersion::V14 && opponents.len() > 1 {
        price_pressure(&mut attackers, me, &opponents, &covered);
    }
    for a in attackers.iter_mut().filter(|a| !a.committed) {
        for lane in &mut a.lanes {
            if covered.contains(&lane.defender) {
                lane.score = -1;
                lane.reason = "lethal_already_assigned";
            }
        }
        a.aim = a
            .lanes
            .iter()
            .filter(|l| l.score >= 0)
            .max_by_key(|l| (l.score, Reverse(l.defender)))
            .map(|l| l.candidate);
    }
    for p in opponents.iter().filter(|p| !covered.contains(&p.seat)) {
        reserve(&mut attackers, me, p);
    }
    if version == super::super::PolicyVersion::V9 {
        guard_air(&mut attackers, me, &opponents, &covered);
    }
    let mut log = details;
    let mut choices = Vec::new();
    for (i, (slot, a)) in offer.choices.iter().zip(attackers).enumerate() {
        if let Some(log) = log.as_deref_mut() {
            log.extend(a.lanes.iter().map(|l| {
                DecisionDetail::new(
                    "attack_lane",
                    l.candidate,
                    l.score,
                    Some(l.candidate) == a.aim,
                    l.reason,
                )
                .in_slot(i)
            }));
        }
        if let Some(index) = a.aim {
            choices.push(ChoiceInput {
                slot: slot.id.clone(),
                values: vec![slot.options[index].clone()],
            });
        }
    }
    Some(Selection { choices })
}
