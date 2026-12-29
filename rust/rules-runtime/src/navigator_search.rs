//! Navigator's bounded shortlist of ordered, already-offered plays.
//! Scores are heuristics, never grants. The engine must still validate the
//! actual source, price, targets and payment of each selected action.

use std::cmp::Ordering;

const PLAYS: usize = 12;
const SOURCES: usize = 40;
const COLORS: usize = 6; // W, U, B, R, G, C. The seventh price column is generic.
const WEIGHTS: [i64; 5] = [100, 82, 70, 58, 48];
const WIDTH: usize = 64;
const KEEP: usize = 16;
const NODES: usize = 4096;

type Ranking = (Vec<(Vec<usize>, i32)>, usize, bool);
const INVALID: Ranking = (Vec::new(), 0, true);

struct Offers {
    scores: Vec<i32>,
    prices: Vec<Vec<u16>>,
    floating: Vec<u16>,
    sources: Vec<u8>,
    conflicts: Vec<u32>,
    rewards: Vec<Vec<i32>>,
    future: Vec<Vec<i32>>,
}

struct Limits {
    max_nodes: usize,
    depth: usize,
    width: usize,
    keep: usize,
}

impl Offers {
    fn valid(&self, limits: &Limits) -> bool {
        let n = self.scores.len();
        n <= PLAYS
            && self.prices.len() == n
            && self.prices.iter().all(|p| p.len() == COLORS + 1)
            && self.floating.len() == COLORS
            && self.sources.len() <= SOURCES
            && self.sources.iter().all(|s| s >> COLORS == 0)
            && self.conflicts.len() == n
            && self.conflicts.iter().all(|m| m >> n == 0)
            && [&self.rewards, &self.future]
                .iter()
                .all(|rows| rows.len() == n && rows.iter().all(|row| row.len() == n))
            && (1..=NODES).contains(&limits.max_nodes)
            && (1..=WEIGHTS.len()).contains(&limits.depth)
            && (1..=WIDTH).contains(&limits.width)
            && (1..=KEEP).contains(&limits.keep)
    }
}

/// Each source can supply one unit. A zero mask can only pay generic costs.
struct Funding {
    supply: [u64; COLORS],
    total: u32,
}

impl Funding {
    fn new(offers: &Offers) -> Self {
        let mut supply = [0; COLORS];
        for (i, mask) in offers.sources.iter().enumerate() {
            for (color, available) in supply.iter_mut().enumerate() {
                if mask & (1 << color) != 0 {
                    *available |= 1 << i;
                }
            }
        }
        let pooled: u32 = offers.floating.iter().copied().map(u32::from).sum();
        Self {
            supply,
            total: pooled + offers.sources.len() as u32,
        }
    }

    /// Find an augmenting path. Units of the same symbol have identical
    /// options, so one attempt visits at most six distinct demand classes.
    fn assign(
        &self,
        color: usize,
        paid: &mut [u64; COLORS],
        free: &mut u64,
        seen: &mut u8,
    ) -> bool {
        *seen |= 1 << color;
        let available = self.supply[color] & *free;
        if available != 0 {
            let bit = available & available.wrapping_neg();
            paid[color] |= bit;
            *free ^= bit;
            return true;
        }
        for other in 0..COLORS {
            let shared = self.supply[color] & paid[other];
            if shared != 0 && *seen & (1 << other) == 0 && self.assign(other, paid, free, seen) {
                let bit = shared & shared.wrapping_neg();
                paid[other] ^= bit;
                paid[color] |= bit;
                return true;
            }
        }
        false
    }

    fn fits(&self, offers: &Offers, used: u32) -> bool {
        let mut cost = [0_u32; COLORS + 1];
        for i in bits(used) {
            for (sum, amount) in cost.iter_mut().zip(&offers.prices[i]) {
                *sum += u32::from(*amount);
            }
        }
        if cost.iter().sum::<u32>() > self.total {
            return false;
        }
        let mut paid = [0_u64; COLORS];
        let mut free = (1_u64 << offers.sources.len()) - 1;
        for color in 0..COLORS {
            let required = cost[color].saturating_sub(u32::from(offers.floating[color]));
            if required > self.supply[color].count_ones() {
                return false;
            }
            for _ in 0..required {
                if !self.assign(color, &mut paid, &mut free, &mut 0) {
                    return false;
                }
            }
        }
        // Unmatched floating mana and unused sources cover the generic remainder.
        true
    }
}

fn bits(mut mask: u32) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if mask == 0 {
            return None;
        }
        let i = mask.trailing_zeros();
        mask &= mask - 1;
        Some(i as usize)
    })
}

#[derive(Clone, Copy, Default)]
struct Line {
    order: [u8; WEIGHTS.len()],
    len: usize,
    used: u32,
    blocked: u32,
    earned: i64, // hundredths of a score unit, excluding any unearned future payoff
    score: i32,
}

impl Line {
    fn path(&self) -> &[u8] {
        &self.order[..self.len]
    }

    fn compare(a: &Self, b: &Self) -> Ordering {
        b.score.cmp(&a.score).then_with(|| a.path().cmp(b.path()))
    }

    fn extend(self, offers: &Offers, play: usize, future: i32) -> Self {
        let mut next = self;
        next.order[self.len] = play as u8;
        next.len += 1;
        next.used |= 1 << play;
        next.blocked |= offers.conflicts[play];
        let triggered: i64 = bits(self.used)
            .map(|i| i64::from(offers.rewards[i][play]))
            .sum();
        next.earned += i64::from(offers.scores[play]) * WEIGHTS[self.len] + triggered * 100;
        let rounded = (next.earned + 50 * next.earned.signum()) / 100;
        next.score = (rounded + i64::from(future)).clamp(i32::MIN.into(), i32::MAX.into()) as i32;
        next
    }
}

/// Preserve the best continuation per distinct lead, then fill remaining
/// slots by score. Return selected lines in full score/lexicographic order.
fn shortlist(mut lines: Vec<Line>, count: usize) -> Vec<Line> {
    lines.sort_unstable_by(Line::compare);
    if lines.len() <= count {
        return lines;
    }
    let mut chosen = Vec::with_capacity(count);
    let mut seen = 0_u32;
    let mut rest = Vec::with_capacity(count);
    for line in lines {
        let lead = 1 << line.order[0];
        if seen & lead == 0 {
            seen |= lead;
            chosen.push(line);
            if chosen.len() == count {
                return chosen;
            }
        } else if rest.len() < count {
            rest.push(line);
        }
    }
    chosen.extend(rest.into_iter().take(count - chosen.len()));
    chosen.sort_unstable_by(Line::compare);
    chosen
}

#[derive(Clone, Copy)]
enum Subset {
    New,
    TooExpensive,
    Payable(i32),
}

fn search(mut offers: Offers, limits: Limits) -> Ranking {
    if !offers.valid(&limits) {
        return INVALID;
    }
    let n = offers.scores.len();
    for i in 0..n {
        offers.conflicts[i] |= 1 << i;
        for j in bits(offers.conflicts[i]) {
            offers.conflicts[j] |= 1 << i;
        }
    }
    let all = (1_u32 << n) - 1;
    let funding = Funding::new(&offers);
    // Only costs and the best unspent partner are order-independent.
    // Directed trigger rewards stay on the line, never in this local memo.
    let mut memo = vec![Subset::New; 1 << n];
    let mut beam = vec![Line::default()];
    let mut results = Vec::new();
    let (mut nodes, mut pruned) = (0, false);
    let depth = limits.depth.min(n);
    'search: for length in 1..=depth {
        let mut choices = Vec::new();
        for line in beam {
            for play in bits(all & !line.blocked) {
                if nodes == limits.max_nodes {
                    pruned = true;
                    break 'search;
                }
                nodes += 1;
                let used = line.used | (1 << play);
                let entry = &mut memo[used as usize];
                if matches!(entry, Subset::New) {
                    *entry = if funding.fits(&offers, used) {
                        let held = all & !(line.blocked | offers.conflicts[play]);
                        let mut best = 0;
                        for i in bits(used) {
                            for j in bits(held) {
                                best = best.max(offers.future[i][j]);
                            }
                        }
                        Subset::Payable(best)
                    } else {
                        Subset::TooExpensive
                    };
                }
                if let Subset::Payable(best) = *entry {
                    let next = line.extend(&offers, play, best);
                    results.push(next);
                    if length < depth && next.blocked != all {
                        choices.push(next);
                    }
                }
            }
        }
        if choices.is_empty() {
            break;
        }
        pruned |= choices.len() > limits.width;
        beam = shortlist(choices, limits.width);
    }
    let plans = shortlist(results, limits.keep)
        .into_iter()
        .map(|line| {
            (
                line.path().iter().copied().map(usize::from).collect(),
                line.score,
            )
        })
        .collect();
    (plans, nodes, pruned)
}

#[cfg(feature = "python")]
pub(crate) mod python {
    use super::*;
    use pyo3::prelude::*;
    use pyo3::types::{PyInt, PyList, PyTuple};

    fn integer<T: TryFrom<i64>>(item: &Bound<'_, PyAny>) -> Option<T> {
        if !item.is_exact_instance_of::<PyInt>() {
            return None;
        }
        T::try_from(item.extract::<i64>().ok()?).ok()
    }

    // Bound both dimensions before copying. Do not run arbitrary iterable,
    // integer-conversion or indexing hooks supplied by callers.
    fn rows<T>(
        value: &Bound<'_, PyAny>,
        limit: usize,
        item: impl Fn(&Bound<'_, PyAny>) -> Option<T>,
    ) -> Option<Vec<T>> {
        if !value.is_exact_instance_of::<PyList>() && !value.is_exact_instance_of::<PyTuple>() {
            return None;
        }
        let n = value.len().ok()?;
        if n > limit {
            return None;
        }
        (0..n).map(|i| item(&value.get_item(i).ok()?)).collect()
    }

    /// Rank compact offered-play indices only. Invalid facts return ([], 0, True).
    #[pyfunction(name = "navigator_search")]
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn rank(
        py: Python<'_>,
        scores: &Bound<'_, PyAny>,
        prices: &Bound<'_, PyAny>,
        floating: &Bound<'_, PyAny>,
        sources: &Bound<'_, PyAny>,
        conflicts: &Bound<'_, PyAny>,
        rewards: &Bound<'_, PyAny>,
        future: &Bound<'_, PyAny>,
        max_nodes: &Bound<'_, PyAny>,
        depth: &Bound<'_, PyAny>,
        width: &Bound<'_, PyAny>,
        keep: &Bound<'_, PyAny>,
    ) -> Ranking {
        let parse = || {
            let offers = Offers {
                scores: rows(scores, PLAYS, integer)?,
                prices: rows(prices, PLAYS, |p| rows(p, COLORS + 1, integer))?,
                floating: rows(floating, COLORS, integer)?,
                sources: rows(sources, SOURCES, integer)?,
                conflicts: rows(conflicts, PLAYS, integer)?,
                rewards: rows(rewards, PLAYS, |r| rows(r, PLAYS, integer))?,
                future: rows(future, PLAYS, |r| rows(r, PLAYS, integer))?,
            };
            let limits = Limits {
                max_nodes: integer(max_nodes)?,
                depth: integer(depth)?,
                width: integer(width)?,
                keep: integer(keep)?,
            };
            Some((offers, limits))
        };
        let Some((offers, limits)) = parse() else {
            return INVALID;
        };
        py.detach(move || search(offers, limits))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn offers(scores: &[i32]) -> Offers {
        let n = scores.len();
        Offers {
            scores: scores.to_vec(),
            prices: vec![vec![0; 7]; n],
            floating: vec![0; 6],
            sources: vec![],
            conflicts: vec![0; n],
            rewards: vec![vec![0; n]; n],
            future: vec![vec![0; n]; n],
        }
    }

    fn limits() -> Limits {
        Limits {
            max_nodes: NODES,
            depth: 5,
            width: WIDTH,
            keep: KEEP,
        }
    }

    #[test]
    fn full_displacement_chain_and_explicit_colorless() {
        let mut o = offers(&[100]);
        o.sources = vec![3, 6, 12, 24, 48, 1, 0];
        o.prices[0] = vec![1; 7];
        assert!(Funding::new(&o).fits(&o, 1));
        o.sources[4] = 16;
        assert!(!Funding::new(&o).fits(&o, 1));
        o.floating[5] = 1;
        assert!(Funding::new(&o).fits(&o, 1));
    }

    fn brute(sources: &[u8], mut left: [u16; 4]) -> bool {
        let Some((&first, others)) = sources.split_first() else {
            return left == [0; 4];
        };
        for k in 0..4 {
            if left[k] > 0 && (k == 3 || first & (1 << k) != 0) {
                left[k] -= 1;
                if brute(others, left) {
                    return true;
                }
                left[k] += 1;
            }
        }
        brute(others, left)
    }

    #[test]
    fn small_source_assignments_match_exhaustive_enumeration() {
        let mut o = offers(&[100]);
        for set in 0..512_u16 {
            o.sources = (0..3).map(|k| ((set >> (3 * k)) & 7) as u8).collect();
            let bank = Funding::new(&o);
            for cost in 0..81_u16 {
                let [w, u, b, g] = std::array::from_fn(|i| cost / 3_u16.pow(i as u32) % 3);
                o.prices[0] = vec![w, u, b, 0, 0, 0, g];
                assert_eq!(
                    bank.fits(&o, 1),
                    brute(&o.sources, [w, u, b, g]),
                    "{set} / {cost}"
                );
            }
        }
    }

    #[test]
    fn triggers_are_directed_and_future_credit_is_not_carried_forward() {
        let mut o = offers(&[100, 200, 300]);
        o.rewards[0][1] = 7;
        o.rewards[0][2] = 11;
        o.rewards[1][2] = 13;
        o.future[0][2] = 59;
        o.future[1][2] = 73;
        let (plans, n, cut) = search(o, limits());
        assert_eq!((n, cut, plans.len()), (15, false, 15));
        assert!(plans.contains(&(vec![0, 1], 100 + 164 + 7 + 73)));
        assert!(plans.contains(&(vec![0, 1, 2], 100 + 164 + 210 + 7 + 11 + 13)));
        assert!(plans.contains(&(vec![2, 1, 0], 300 + 164 + 70)));
    }

    #[test]
    fn no_duplicate_or_conflicting_options_or_double_spent_mana() {
        let mut o = offers(&[100, 100, 100]);
        o.conflicts[0] = 1 << 1;
        o.future[1][0] = 1000;
        o.prices[0][0] = 1;
        o.prices[2][0] = 1;
        o.sources = vec![3, 0];
        let (plans, _, _) = search(o, limits());
        assert_eq!(
            plans,
            vec![
                (vec![1, 2], 182),
                (vec![2, 1], 182),
                (vec![0], 100),
                (vec![1], 100),
                (vec![2], 100)
            ]
        );
    }

    #[test]
    fn diversity_keeps_the_best_of_each_lead_with_stable_ties() {
        let mut o = offers(&[100, 100, 100]);
        o.rewards[0][1] = 100;
        o.rewards[0][2] = 90;
        let (plans, n, cut) = search(
            o,
            Limits {
                depth: 2,
                keep: 3,
                ..limits()
            },
        );
        assert_eq!((n, cut), (9, false));
        assert_eq!(
            plans,
            vec![(vec![0, 1], 282), (vec![1, 0], 182), (vec![2, 0], 182)]
        );
    }

    #[test]
    fn bounded_partial_results_and_pruned_width() {
        let result = search(
            offers(&[1; 12]),
            Limits {
                max_nodes: 7,
                ..limits()
            },
        );
        assert_eq!((result.0.len(), result.1, result.2), (7, 7, true));
        assert_eq!(result.0[0], (vec![0], 1));
        let (lines, n, pruned) = search(
            offers(&[100; 12]),
            Limits {
                width: 1,
                ..limits()
            },
        );
        assert_eq!((lines.len(), n, pruned), (16, 12 + 11 + 10 + 9 + 8, true));
        assert_eq!(lines[0], (vec![0, 1, 2, 3, 4], 358));
        let mut impossible = offers(&[10; 12]);
        impossible.prices.iter_mut().for_each(|p| p[6] = 1);
        assert_eq!(search(impossible, limits()), (vec![], 12, false));
    }

    #[test]
    fn rejects_bad_shapes_masks_and_limits_without_partial_search() {
        assert_eq!(search(offers(&[]), limits()), (vec![], 0, false));
        assert_eq!(search(offers(&[1; 13]), limits()), INVALID);
        assert_eq!(
            search(
                offers(&[1]),
                Limits {
                    depth: 6,
                    ..limits()
                }
            ),
            INVALID
        );
        assert_eq!(
            search(
                offers(&[1]),
                Limits {
                    max_nodes: NODES + 1,
                    ..limits()
                }
            ),
            INVALID
        );
        assert_eq!(
            search(
                offers(&[1]),
                Limits {
                    width: 0,
                    ..limits()
                }
            ),
            INVALID
        );
        assert_eq!(
            search(
                offers(&[1]),
                Limits {
                    keep: 17,
                    ..limits()
                }
            ),
            INVALID
        );
        let mut o = offers(&[100]);
        o.conflicts[0] = 2;
        assert_eq!(search(o, limits()), INVALID);
        let mut o = offers(&[100]);
        o.sources.push(64);
        assert_eq!(search(o, limits()), INVALID);
        let mut o = offers(&[100]);
        o.future[0].clear();
        assert_eq!(search(o, limits()), INVALID);
    }

    #[test]
    fn legal_large_integers_never_wrap() {
        let mut o = offers(&[i32::MAX; 5]);
        o.prices[0][0] = u16::MAX;
        o.prices[1][0] = u16::MAX;
        o.floating[0] = u16::MAX;
        o.future[0][2] = i32::MAX;
        o.rewards[0][2] = i32::MAX;
        let (plans, _, _) = search(o, limits());
        assert!(
            plans
                .iter()
                .all(|(p, v)| *v == i32::MAX && (!p.contains(&0) || !p.contains(&1)))
        );
        let (plans, _, _) = search(offers(&[i32::MIN; 2]), limits());
        assert!(plans.iter().all(|(_, v)| *v == i32::MIN));
    }
}
