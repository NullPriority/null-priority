//! Joint defensive assignments on the acting seat's issued blocker graph.
//! Only simple attacks on the player are considered. The legal-action
//! authority still validates the result as one ordinary command.
use super::{
    BTreeMap, CardType, CardView, ChoiceInput, DecisionDetail, Keyword, Observation, Offer, SeatId,
    Selection, choice_object, combat_status, damage, declaration_slot_id, early_hit, lethal, power,
    priority, remaining_toughness, wins_exchange,
};

// Keep even large token boards bounded. The fallback is V7's linear scan.
const BLOCKERS: usize = 8;
const ATTACKERS: usize = 12;
const MAX_JOINS: usize = 45_000;

#[derive(Clone, Copy, Default)]
struct Assignment {
    slots: [Option<usize>; BLOCKERS],
    points: i64,
    prevented: i64,
    lethal_commanders: usize,
}

#[derive(Clone, Copy)]
struct Edge {
    slot: usize,
    candidate: usize,
    score: i64,
    reason: &'static str,
}

struct Threat<'a> {
    card: &'a CardView,
    edges: Vec<Edge>,
    bonus: i64,
    commander_lethal: bool,
}

impl Threat<'_> {
    fn hits(&self) -> i64 {
        damage(self.card)
            + self.bonus
                * if self.card.keywords.contains(&Keyword::DoubleStrike) {
                    2
                } else {
                    1
                }
    }

    fn kills(&self, blocker: &CardView) -> bool {
        if self.bonus == 0 {
            return wins_exchange(self.card, blocker);
        }
        if early_hit(blocker) && lethal(blocker, self.card, power(blocker)) {
            return early_hit(self.card)
                && lethal(self.card, blocker, power(self.card) + self.bonus);
        }
        lethal(self.card, blocker, self.hits())
    }
}

fn loss(card: &CardView) -> i64 {
    let recurring = i64::from(card.keywords.contains(&Keyword::Lifelink)) * 4;
    4 + i64::from(priority::card_value(card)) + recurring
}

fn single(threat: &Threat<'_>, guard: &CardView) -> (i64, &'static str) {
    let attacker = threat.card;
    let avoid = threat.hits();
    let dies = threat.kills(guard);
    let kills = if threat.bonus > 0
        && early_hit(attacker)
        && lethal(attacker, guard, power(attacker) + threat.bonus)
    {
        early_hit(guard) && lethal(guard, attacker, power(guard))
    } else {
        wins_exchange(guard, attacker)
    };
    let balance = if kills { loss(attacker) } else { 0 } - if dies { loss(guard) } else { 0 };
    let reason = match (kills, dies) {
        (true, false) => "free_removal",
        (true, true) => "trade",
        (false, true) => "sacrifice_for_life",
        _ => "safe_block",
    };
    (balance * 4 + avoid * 3, reason)
}

/// A two-creature block gets credit for killing only when no individual
/// blocker would do the same. Charge the worst available damage split.
fn pair(threat: &Threat<'_>, a: &CardView, b: &CardView) -> Option<i64> {
    let attacker = threat.card;
    if [attacker, a, b].iter().any(|c| {
        early_hit(c)
            || c.keywords.contains(&Keyword::Deathtouch)
            || c.keywords.contains(&Keyword::Wither)
            || c.keywords.contains(&Keyword::Infect)
    }) || wins_exchange(a, attacker)
        || wins_exchange(b, attacker)
        || !lethal(a, attacker, power(a) + power(b))
    {
        return None;
    }
    let cost_a = if threat.kills(a) { loss(a) } else { 0 };
    let cost_b = if threat.kills(b) { loss(b) } else { 0 };
    // A replacement can amplify two one-point assignments. It cannot
    // generate damage from a zero-point assignment.
    let required = |c: &CardView| (remaining_toughness(c) - threat.bonus).max(1);
    let risk = if power(attacker) >= required(a) + required(b) {
        cost_a + cost_b
    } else {
        cost_a.max(cost_b)
    };
    Some((loss(attacker) - risk) * 4 + threat.hits() * 3)
}

/// Enumerate disjoint one- and two-blocker assignments. Keep one best
/// objective per (occupied slots, prevention needed to survive) pair.
/// No candidate reads the actual future attacker damage assignments.
fn solve(threats: &[Threat<'_>], guards: &[&CardView], need: i64) -> Option<Assignment> {
    let mut states = BTreeMap::from([((0u16, 0i64), Assignment::default())]);
    let mut budget = MAX_JOINS;
    for threat in threats {
        let mut next = states.clone();
        for (&(occupied, _), prior) in &states {
            let mut consider = |score: i64, first: Edge, second: Option<Edge>| -> Option<()> {
                budget = budget.checked_sub(1)?;
                let mask = (1u16 << first.slot) | second.map_or(0, |b| 1u16 << b.slot);
                if mask & occupied != 0
                    || (!threat.commander_lethal && score <= 0 && prior.prevented >= need)
                {
                    return Some(());
                }
                let mut proposed = *prior;
                proposed.slots[first.slot] = Some(first.candidate);
                if let Some(other) = second {
                    proposed.slots[other.slot] = Some(other.candidate);
                }
                proposed.lethal_commanders += usize::from(threat.commander_lethal);
                proposed.points += score;
                proposed.prevented += threat.hits();
                let key = (occupied | mask, proposed.prevented.min(need));
                if next.get(&key).is_none_or(|old| {
                    (old.lethal_commanders, old.points, old.prevented)
                        < (
                            proposed.lethal_commanders,
                            proposed.points,
                            proposed.prevented,
                        )
                }) {
                    next.insert(key, proposed);
                }
                Some(())
            };
            for (i, edge) in threat.edges.iter().enumerate() {
                if occupied & (1 << edge.slot) != 0 {
                    continue;
                }
                consider(edge.score, *edge, None)?;
                for other in &threat.edges[i + 1..] {
                    if occupied & (1 << other.slot) != 0 || other.slot == edge.slot {
                        continue;
                    }
                    if let Some(score) = pair(threat, guards[edge.slot], guards[other.slot]) {
                        consider(score, *edge, Some(*other))?;
                    }
                }
            }
        }
        states = next;
    }
    states.into_values().max_by_key(|a| {
        (
            a.prevented.min(need),
            a.lethal_commanders,
            a.points,
            a.prevented,
            std::cmp::Reverse(a.slots.iter().flatten().count()),
        )
    })
}

pub(in crate::game::policy) fn plan_blocks(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    details: Option<&mut Vec<DecisionDetail>>,
) -> Option<Selection> {
    if !(1..=BLOCKERS).contains(&offer.choices.len())
        || view.attacks.len() > ATTACKERS
        || !view.attack_bands.is_empty()
    {
        return None;
    }
    let me = view.player(seat)?;
    let current: BTreeMap<_, _> = view
        .players
        .iter()
        .flat_map(|p| &p.battlefield)
        .map(|c| (c.reference, c))
        .collect();
    let mut threats = BTreeMap::new();
    let mut incoming = 0i64;
    for attack in view.attacks.iter().filter(|a| a.defender == seat) {
        if attack.permanent.is_some() {
            return None;
        }
        let card = *current.get(&attack.attacker)?;
        if card.keywords.iter().any(|k| {
            matches!(
                k,
                Keyword::Menace | Keyword::Trample | Keyword::Infect | Keyword::Wither
            )
        }) || damage(card) <= 0
        {
            return None;
        }
        let bonus = view
            .attack_estimates
            .get(&card.reference)
            .map_or(0, |v| v.0);
        let mut threat = Threat {
            card,
            edges: Vec::new(),
            bonus,
            commander_lethal: false,
        };
        let damage = threat.hits();
        threat.commander_lethal = view
            .commander_remaining
            .get(&(card.reference, seat))
            .is_some_and(|&remaining| damage > 0 && damage >= i64::from(remaining));
        incoming += damage;
        threats.insert(card.reference, threat);
    }
    if offer.choices.len() == 1 && !threats.values().any(|t| t.commander_lethal) {
        return None;
    }
    let allowed: BTreeMap<_, _> = me
        .battlefield
        .iter()
        .map(|c| (declaration_slot_id(c.reference), c))
        .collect();
    let mut guards = Vec::new();
    for (slot_id, slot) in offer.choices.iter().enumerate() {
        if slot.min != 0 || slot.max != 1 || slot.options.len() > ATTACKERS {
            return None;
        }
        let guard = *allowed.get(&slot.id)?;
        if guard.tapped || combat_status(guard).0 || !guard.card_types.contains(&CardType::Creature)
        {
            return None;
        }
        guards.push(guard);
        for (candidate, target) in slot.options.iter().enumerate() {
            let threat = threats.get_mut(&choice_object(target)?)?;
            if threat.edges.iter().any(|edge| edge.slot == slot_id) {
                return None;
            }
            let (score, reason) = single(threat, guard);
            threat.edges.push(Edge {
                slot: slot_id,
                candidate,
                score,
                reason,
            });
        }
    }
    let threats: Vec<_> = threats.into_values().collect();
    let need = (incoming - i64::from(me.life) + 1).max(0);
    let solution = solve(&threats, &guards, need)?;
    if let Some(log) = details {
        for threat in &threats {
            let taken = |e: &Edge| solution.slots[e.slot] == Some(e.candidate);
            let joint = threat.edges.iter().filter(|e| taken(e)).count() > 1;
            for edge in &threat.edges {
                let selected = taken(edge);
                let why = if selected && threat.commander_lethal {
                    "stop_commander_lethal"
                } else if selected && joint {
                    "joint_removal"
                } else if selected && edge.score <= 0 {
                    "avoid_lethal"
                } else {
                    edge.reason
                };
                log.push(
                    DecisionDetail::new("block_pair", edge.candidate, edge.score, selected, why)
                        .in_slot(edge.slot),
                );
            }
        }
    }
    let mut choices = Vec::new();
    for (slot, index) in offer.choices.iter().zip(solution.slots) {
        if let Some(index) = index {
            choices.push(ChoiceInput {
                slot: slot.id.clone(),
                values: vec![slot.options[index].clone()],
            });
        }
    }
    Some(Selection { choices })
}
