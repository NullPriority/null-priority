//! Unified, deterministic, lex-scored mana-capability and auto-tap solver.
//!
//! Replaces split unpriced/ordered searches with a single branch-and-bound
//! kernel featuring:
//! - Total lexicographic `PlanScore` (follow-ups, life loss, consumed sources,
//!   activations, conditional uses, color waste, flexibility spent)
//! - Stack-allocated 6-color-hub Dinic max-flow feasibility bound
//! - `class_id` + `multiplicity` symmetry collapsing
//! - Canonical price-input payment dominance
//! - Two-phase ordering (Phase A: priced/consuming; Phase B: unpriced B&B)
//! - Bounded transposition table (`MAX_VISITED = 65_536`) and `VISIT_LIMIT = 250_000`

use std::cell::Cell;
use std::collections::HashMap;

use crate::mana_search::{Pool, checked_add_pools, pool_satisfies_demand};

pub const MANA_SOLVER_ABI: u32 = 1;
pub const MAX_VISITED: usize = 65_536;
pub const VISIT_LIMIT: usize = 250_000;
const FOLLOWUP_VISIT_LIMIT: usize = 8_192;
const MAX_FLOW_BUCKETS: usize = 128;

/// Total lexicographic objective vector. Smaller is strictly better.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct PlanScore {
    pub missed_followup_weight: u16,
    /// Immediate life loss plus minimum life loss needed to pay follow-ups.
    /// Equal to `life_loss` when no follow-ups are evaluated.
    pub total_life_loss: i64,
    /// Prefer keeping pain-free follow-ups open when total life loss ties.
    pub followup_life_loss: i64,
    pub life_loss: i64,
    pub consumed_sources: u16,
    pub activations: u16,
    pub conditional_uses: u16,
    pub color_waste: u32,
    pub flexibility_spent: u32,
}

impl PlanScore {
    pub const ZERO: Self = Self {
        missed_followup_weight: 0,
        total_life_loss: 0,
        followup_life_loss: 0,
        life_loss: 0,
        consumed_sources: 0,
        activations: 0,
        conditional_uses: 0,
        color_waste: 0,
        flexibility_spent: 0,
    };
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SolverMode {
    pub gain: Pool,
    pub snow_gain: Pool,
    pub price: Option<(Pool, i64)>,
    pub life_loss: i64,
    pub life_payment_only: i64,
    pub consumed: bool,
    pub conditional: bool,
    /// Intrinsic flexibility cost when tapped purely for generic mana.
    /// Pure `{C}` (including painland tapped for `{C}`) has cost 0;
    /// single-color basic/non-pain has cost 2; multi-color has 3 * colors.
    pub flexibility_cost: u32,
}

impl SolverMode {
    pub fn net_total_gain(&self) -> i64 {
        let gain_sum: i64 = self.gain.iter().copied().sum();
        let price_sum = self
            .price
            .map(|(fixed, generic)| fixed.iter().copied().sum::<i64>() + generic)
            .unwrap_or(0);
        gain_sum - price_sum
    }

    pub fn color_bits(&self) -> u8 {
        let mut bits = 0u8;
        for (i, &amt) in self.gain.iter().enumerate() {
            if amt > 0 {
                bits |= 1 << i;
            }
        }
        bits
    }

    pub fn default_flexibility_cost(gain: Pool, source_color_count: u32) -> u32 {
        let has_colored = gain[..5].iter().any(|&v| v > 0);
        let has_colorless = gain[5] > 0;
        if !has_colored && has_colorless {
            0
        } else if source_color_count <= 1 {
            2
        } else {
            3 * source_color_count
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SolverSource {
    pub id: u16,
    pub ref_rank: u32,
    pub class_id: u16,
    pub snow: bool,
    pub treasure: bool,
    pub consumed_matters: bool,
    pub modes: Vec<SolverMode>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SolverDemand {
    pub fixed: Pool,
    pub generic: i64,
    pub reserve: Pool,
}

impl SolverDemand {
    pub fn required_with_reserve(&self) -> Option<Pool> {
        checked_add_pools(self.fixed, self.reserve)
    }

    pub fn total_required(&self) -> i64 {
        self.fixed.iter().sum::<i64>() + self.reserve.iter().sum::<i64>() + self.generic
    }

    pub fn satisfied_by(&self, pool: Pool) -> bool {
        pool_satisfies_demand(pool, self.fixed, self.reserve, self.generic)
    }
}

/// Optional (or soft-reserved) follow-up demand, such as Extort (`{W} OR {B}`)
/// or an instant/flash card in hand.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct FollowupDemand {
    pub weight: u16,
    pub options: Vec<SolverDemand>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SolverStep {
    pub source_id: u16,
    pub mode_index: usize,
    pub payment: Pool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SolverSolution {
    pub steps: Vec<SolverStep>,
    pub final_pool: Pool,
    pub score: PlanScore,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SolverStatus {
    Optimal,
    /// Search reached its visit limit with a valid feasible incumbent; optimality is not proven.
    BoundedIncumbent,
    Unpayable,
    BudgetExceeded,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SolverReport {
    pub status: SolverStatus,
    pub solution: Option<SolverSolution>,
    pub visits: usize,
    pub budget_exceeded: bool,
}

impl SolverReport {
    pub fn is_optimal(&self) -> bool {
        self.status == SolverStatus::Optimal
    }

    pub fn has_incumbent(&self) -> bool {
        self.solution.is_some()
    }

    /// Converts to the compatibility 3-variant `SolverOutcome`, never claiming
    /// `Optimal` for a truncated `BoundedIncumbent`.
    pub fn into_outcome(self) -> SolverOutcome {
        match (self.status, self.solution) {
            (SolverStatus::Optimal, Some(sol)) => SolverOutcome::Optimal(sol),
            (SolverStatus::BoundedIncumbent | SolverStatus::BudgetExceeded, _) => {
                SolverOutcome::BudgetExceeded
            }
            (SolverStatus::Optimal, None) | (SolverStatus::Unpayable, _) => {
                SolverOutcome::Unpayable
            }
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum SolverOutcome {
    Optimal(SolverSolution),
    Unpayable,
    BudgetExceeded,
}

/// Stack-allocated 6-color-hub Dinic max-flow for exact feasibility bounds on
/// unit-capacity multi-color unpriced sources.
struct StackDinic {
    // Nodes: 0 = SRC, 1..=6 = colors W..C, 7..=7+b = buckets, sink = 7+b
    head: [i32; MAX_FLOW_BUCKETS + 8],
    to: [u16; (MAX_FLOW_BUCKETS * 8 + 16) * 2],
    cap: [i64; (MAX_FLOW_BUCKETS * 8 + 16) * 2],
    next: [i32; (MAX_FLOW_BUCKETS * 8 + 16) * 2],
    edge_count: usize,
    node_count: usize,
}

impl StackDinic {
    fn new(node_count: usize) -> Self {
        Self {
            head: [-1; MAX_FLOW_BUCKETS + 8],
            to: [0; (MAX_FLOW_BUCKETS * 8 + 16) * 2],
            cap: [0; (MAX_FLOW_BUCKETS * 8 + 16) * 2],
            next: [-1; (MAX_FLOW_BUCKETS * 8 + 16) * 2],
            edge_count: 0,
            node_count,
        }
    }

    #[inline]
    fn add_edge(&mut self, u: usize, v: usize, c: i64) {
        if c <= 0 {
            return;
        }
        let e = self.edge_count;
        self.to[e] = v as u16;
        self.cap[e] = c;
        self.next[e] = self.head[u];
        self.head[u] = e as i32;
        self.edge_count += 1;

        let rev = self.edge_count;
        self.to[rev] = u as u16;
        self.cap[rev] = 0;
        self.next[rev] = self.head[v];
        self.head[v] = rev as i32;
        self.edge_count += 1;
    }

    fn bfs(&self, src: usize, sink: usize, level: &mut [i32; MAX_FLOW_BUCKETS + 8]) -> bool {
        level[..self.node_count].fill(-1);
        level[src] = 0;
        let mut queue = [0u16; MAX_FLOW_BUCKETS + 8];
        let mut qh = 0usize;
        let mut qt = 0usize;
        queue[qt] = src as u16;
        qt += 1;
        while qh < qt {
            let u = queue[qh] as usize;
            qh += 1;
            let mut e = self.head[u];
            while e != -1 {
                let ei = e as usize;
                let v = self.to[ei] as usize;
                if self.cap[ei] > 0 && level[v] == -1 {
                    level[v] = level[u] + 1;
                    if v == sink {
                        return true;
                    }
                    queue[qt] = v as u16;
                    qt += 1;
                }
                e = self.next[ei];
            }
        }
        level[sink] != -1
    }

    fn dfs(
        &mut self,
        u: usize,
        sink: usize,
        pushed: i64,
        level: &[i32; MAX_FLOW_BUCKETS + 8],
        it: &mut [i32; MAX_FLOW_BUCKETS + 8],
    ) -> i64 {
        if u == sink || pushed == 0 {
            return pushed;
        }
        let mut total = 0i64;
        while it[u] != -1 {
            let ei = it[u] as usize;
            let v = self.to[ei] as usize;
            if self.cap[ei] > 0 && level[v] == level[u] + 1 {
                let tr = self.dfs(v, sink, (pushed - total).min(self.cap[ei]), level, it);
                if tr > 0 {
                    self.cap[ei] -= tr;
                    self.cap[ei ^ 1] += tr;
                    total += tr;
                    if total == pushed {
                        return total;
                    }
                }
            }
            it[u] = self.next[ei];
        }
        total
    }

    fn max_flow(&mut self, src: usize, sink: usize) -> i64 {
        let mut flow = 0i64;
        let mut level = [-1i32; MAX_FLOW_BUCKETS + 8];
        let mut it = [0i32; MAX_FLOW_BUCKETS + 8];
        while self.bfs(src, sink, &mut level) {
            it[..self.node_count].copy_from_slice(&self.head[..self.node_count]);
            loop {
                let pushed = self.dfs(src, sink, i64::MAX, &level, &mut it);
                if pushed == 0 {
                    break;
                }
                flow += pushed;
            }
        }
        flow
    }
}

/// Checks via 6-color-hub Dinic max-flow whether unit single-pip modes from
/// `buckets` (`(color_mask, available_count)`) can cover the remaining fixed
/// deficits `deficit[0..6]`. Returns `true` if coverable or if too many buckets
/// for the stack bound (sound conservative over-approximation).
pub fn can_cover_fixed_deficits_flow(deficit: Pool, buckets: &[(u8, i64)]) -> bool {
    let total_need: i64 = deficit.iter().copied().sum();
    if total_need == 0 {
        return true;
    }
    if buckets.len() > MAX_FLOW_BUCKETS {
        let mut cap = 0i64;
        let mut mask = 0u8;
        for &(m, c) in buckets {
            if c > 0 {
                cap += c;
                mask |= m;
            }
        }
        if cap < total_need {
            return false;
        }
        return (0..6).all(|i| deficit[i] == 0 || (mask & (1 << i)) != 0);
    }
    let src = 0usize;
    let sink = 7 + buckets.len();
    let mut dinic = StackDinic::new(sink + 1);
    for c in 0..6 {
        if deficit[c] > 0 {
            dinic.add_edge(1 + c, sink, deficit[c]);
        }
    }
    for (bi, &(mask, count)) in buckets.iter().enumerate() {
        if count <= 0 || mask == 0 {
            continue;
        }
        let bnode = 7 + bi;
        dinic.add_edge(src, bnode, count);
        for c in 0..6 {
            if deficit[c] > 0 && (mask & (1 << c)) != 0 {
                dinic.add_edge(bnode, 1 + c, count);
            }
        }
    }
    dinic.max_flow(src, sink) >= total_need
}

/// Collapses interchangeable sources into buckets keyed by structural class.
#[derive(Clone, Debug)]
struct CollapsedBucket {
    class_id: u16,
    source_ids: Vec<u16>,
    modes: Vec<SolverMode>,
    has_priced: bool,
    consumed_matters: bool,
    max_net_gain: i64,
    min_life_per_mana: i64,
    unit_color_mask: u8,
    is_pure_unit_unpriced: bool,
}

fn build_buckets(sources: &[SolverSource]) -> Vec<CollapsedBucket> {
    let mut buckets: Vec<CollapsedBucket> = Vec::new();
    let mut by_class: HashMap<u16, usize> = HashMap::new();
    let mut sorted: Vec<&SolverSource> = sources.iter().collect();
    sorted.sort_by_key(|s| (s.ref_rank, s.id));

    for source in sorted {
        if source.modes.is_empty() {
            continue;
        }
        let can_collapse = !source.consumed_matters && !source.snow && !source.treasure;
        if can_collapse {
            if let Some(&idx) = by_class.get(&source.class_id) {
                if buckets[idx].modes == source.modes && !buckets[idx].consumed_matters {
                    buckets[idx].source_ids.push(source.id);
                    continue;
                }
            }
        }
        let has_priced = source.modes.iter().any(|m| m.price.is_some());
        let max_net_gain = source
            .modes
            .iter()
            .map(SolverMode::net_total_gain)
            .max()
            .unwrap_or(0)
            .max(0);
        let min_life_per_mana = source.modes.iter().map(|m| m.life_loss).min().unwrap_or(0);
        let mut unit_mask = 0u8;
        let is_pure_unit_unpriced = !has_priced
            && source.modes.iter().all(|m| {
                let total: i64 = m.gain.iter().sum();
                if total == 1 {
                    for (c, &amt) in m.gain.iter().enumerate() {
                        if amt == 1 {
                            unit_mask |= 1 << c;
                        }
                    }
                    true
                } else {
                    false
                }
            });
        let idx = buckets.len();
        if can_collapse {
            by_class.entry(source.class_id).or_insert(idx);
        }
        buckets.push(CollapsedBucket {
            class_id: source.class_id,
            source_ids: vec![source.id],
            modes: source.modes.clone(),
            has_priced,
            consumed_matters: source.consumed_matters,
            max_net_gain,
            min_life_per_mana,
            unit_color_mask: unit_mask,
            is_pure_unit_unpriced,
        });
    }
    buckets
}

/// Canonical price-input payments for `price = (fixed, generic)` from `pool`.
/// Spends `{C}` first, then lowest-scarcity surplus colors above `protect`,
/// deduplicating equivalent post-payment pools.
fn canonical_price_payments(
    pool: Pool,
    fixed: Pool,
    generic: i64,
    protect: Pool,
    scarcity: [u32; 6],
) -> Vec<Pool> {
    let mut base_rem = pool;
    for i in 0..6 {
        if base_rem[i] < fixed[i] {
            return Vec::new();
        }
        base_rem[i] -= fixed[i];
    }
    if generic == 0 {
        return vec![fixed];
    }
    let avail_total: i64 = base_rem.iter().sum();
    if avail_total < generic {
        return Vec::new();
    }
    // Preference order for spending generic input: C (5) first, then lowest scarcity.
    let mut order = [0usize, 1, 2, 3, 4, 5];
    order.sort_by_key(|&c| (if c == 5 { 0u8 } else { 1u8 }, scarcity[c], c));

    let mut results: Vec<Pool> = Vec::new();
    let mut seen_post: Vec<Pool> = Vec::new();

    // Greedy canonical pick #1: spend surplus above `protect` in preference order.
    let mut payment = fixed;
    let mut need = generic;
    for &c in &order {
        if need == 0 {
            break;
        }
        let surplus = (base_rem[c] - protect[c]).max(0);
        let take = surplus.min(need);
        payment[c] += take;
        need -= take;
    }
    // If still short, dip into protected colors in preference order (allows Signet filtering!).
    for &c in &order {
        if need == 0 {
            break;
        }
        let rem = base_rem[c] - (payment[c] - fixed[c]);
        let take = rem.min(need);
        payment[c] += take;
        need -= take;
    }
    let mut record_payment = |payment: Pool| {
        let mut post = pool;
        for i in 0..6 {
            post[i] -= payment[i];
        }
        if !seen_post.contains(&post) {
            seen_post.push(post);
            results.push(payment);
        }
    };
    if need == 0 {
        record_payment(payment);
    }

    // Also include single-color and distinct two-color alternatives for small prices
    // (e.g., Signet `{1}` spending `{W}` vs `{C}` vs `{B}`, or `{2}` across `{W, B, U}`
    // when distinct colors exist and could affect follow-ups).
    if matches!(generic, 1 | 2) {
        for &c in &order {
            if base_rem[c] >= generic {
                let mut alt = fixed;
                alt[c] += generic;
                record_payment(alt);
            }
        }
    }
    if generic == 2 {
        for i in 0..order.len() {
            let c1 = order[i];
            if base_rem[c1] < 1 {
                continue;
            }
            for &c2 in &order[i + 1..] {
                if base_rem[c2] < 1 {
                    continue;
                }
                let mut alt = fixed;
                alt[c1] += 1;
                alt[c2] += 1;
                record_payment(alt);
            }
        }
    }
    results
}

#[inline]
fn color_waste_and_flex(
    mode: &SolverMode,
    still_needed_fixed: Pool,
    scarcity: [u32; 6],
) -> (u32, u32) {
    // Check if this mode satisfies any fixed colored pip still needed.
    let satisfies_fixed = (0..5).any(|c| mode.gain[c] > 0 && still_needed_fixed[c] > 0);
    let mut waste = 0u32;
    let mut used_for_generic = true;
    if satisfies_fixed {
        used_for_generic = false;
        // Count only extra colored pips beyond the still-needed fixed amount.
        for c in 0..5 {
            if mode.gain[c] > 0 {
                let excess = (mode.gain[c] - still_needed_fixed[c]).max(0) as u32;
                waste = waste.saturating_add(excess.saturating_mul(scarcity[c]));
            }
        }
    } else {
        for c in 0..5 {
            if mode.gain[c] > 0 {
                waste = waste.saturating_add((mode.gain[c] as u32).saturating_mul(scarcity[c]));
            }
        }
    }
    let flex = if used_for_generic {
        mode.flexibility_cost
    } else {
        0
    };
    (waste, flex)
}

#[derive(Clone, Eq, PartialEq, Hash)]
struct VisitKey {
    phase: u8,
    bucket_idx: usize,
    min_feeder: usize,
    counts: Vec<u8>,
    pool: Pool,
    life_loss: i64,
    life_paid: i64,
}

struct SolverCtx<'a> {
    buckets: &'a [CollapsedBucket],
    priced_indices: Vec<usize>,
    unpriced_indices: Vec<usize>,
    primary: SolverDemand,
    required: Pool,
    followups: &'a [FollowupDemand],
    scarcity: [u32; 6],
    life_budget: Option<i64>,
    max_life_loss: Option<i64>,
    visit_limit: usize,
    visits: usize,
    budget_exceeded: bool,
    followup_budget_exceeded: Cell<bool>,
    visited: HashMap<VisitKey, PlanScore>,
    best: Option<SolverSolution>,
    evaluate_followups: bool,
}

impl SolverCtx<'_> {
    fn optimistic_reachable(&self, pool: Pool, counts: &[u8]) -> bool {
        let total_pool: i64 = pool.iter().sum();
        let mut deficit = [0i64; 6];
        let mut total_deficit = 0i64;
        for i in 0..6 {
            if pool[i] < self.required[i] {
                deficit[i] = self.required[i] - pool[i];
                total_deficit += deficit[i];
            }
        }
        let need_total = self.primary.total_required();
        let mut max_extra_total = 0i64;
        let mut max_color_gain = [0i64; 6];
        let mut unit_buckets: Vec<(u8, i64)> = Vec::new();
        let mut all_unit_unpriced = true;

        for (bi, bucket) in self.buckets.iter().enumerate() {
            let rem = i64::from(counts[bi]);
            if rem <= 0 {
                continue;
            }
            max_extra_total += rem * bucket.max_net_gain;
            if bucket.is_pure_unit_unpriced {
                unit_buckets.push((bucket.unit_color_mask, rem));
            } else {
                all_unit_unpriced = false;
                for m in &bucket.modes {
                    for c in 0..6 {
                        if m.gain[c] > 0 {
                            max_color_gain[c] += rem * m.gain[c];
                        }
                    }
                }
            }
        }
        if total_pool + max_extra_total < need_total {
            return false;
        }
        if total_deficit > 0 && all_unit_unpriced {
            return can_cover_fixed_deficits_flow(deficit, &unit_buckets);
        }
        // Check each color deficit against non-unit max gains + unit flow fallback.
        for c in 0..6 {
            if deficit[c] > 0 {
                let unit_cap: i64 = unit_buckets
                    .iter()
                    .filter(|&&(m, _)| (m & (1 << c)) != 0)
                    .map(|&(_, r)| r)
                    .sum();
                if max_color_gain[c] + unit_cap < deficit[c] {
                    return false;
                }
            }
        }
        // Check remaining fixed demand after subtracting non-unit upper bounds.
        if total_deficit > 0 {
            let mut residual = [0i64; 6];
            for c in 0..6 {
                residual[c] = (deficit[c] - max_color_gain[c]).max(0);
            }
            if !can_cover_fixed_deficits_flow(residual, &unit_buckets) {
                return false;
            }
        }
        true
    }

    fn evaluate_followup_cost(
        &self,
        leftover_pool: Pool,
        counts: &[u8],
        life_paid: i64,
        life_loss: i64,
    ) -> (u16, i64) {
        if !self.evaluate_followups || self.followups.is_empty() {
            return (0, 0);
        }
        let rem_life_budget = self.life_budget.map(|b| (b - life_paid).max(0));
        let rem_max_life_loss = self.max_life_loss.map(|b| (b - life_loss).max(0));
        // Build remaining sources from bucket counts.
        let mut remaining_sources: Vec<SolverSource> = Vec::new();
        for (bi, bucket) in self.buckets.iter().enumerate() {
            let rem = counts[bi] as usize;
            let start = bucket.source_ids.len() - rem;
            for &sid in &bucket.source_ids[start..] {
                remaining_sources.push(SolverSource {
                    id: sid,
                    ref_rank: u32::from(sid),
                    class_id: bucket.class_id,
                    snow: false,
                    treasure: false,
                    consumed_matters: bucket.consumed_matters,
                    modes: bucket.modes.clone(),
                });
            }
        }
        let mut missed = 0u16;
        let mut followup_life = 0i64;
        for followup in self.followups {
            let mut best_opt_life: Option<i64> = None;
            for &opt in &followup.options {
                // Fast check directly against leftover pool first (costs 0 life).
                if opt.satisfied_by(leftover_pool) {
                    best_opt_life = Some(0);
                    break;
                }
                let report = solve_inner_report(
                    leftover_pool,
                    &remaining_sources,
                    opt,
                    &[],
                    self.scarcity,
                    rem_life_budget,
                    rem_max_life_loss,
                    FOLLOWUP_VISIT_LIMIT,
                    false,
                );
                if report.budget_exceeded {
                    self.followup_budget_exceeded.set(true);
                }
                if let Some(sol) = report.solution {
                    best_opt_life = Some(match best_opt_life {
                        None => sol.score.life_loss,
                        Some(prev) => prev.min(sol.score.life_loss),
                    });
                    if best_opt_life == Some(0) {
                        break;
                    }
                }
            }
            match best_opt_life {
                Some(cost) => followup_life = followup_life.saturating_add(cost),
                None => missed = missed.saturating_add(followup.weight),
            }
        }
        (missed, followup_life)
    }

    fn leftover_after_primary(&self, pool: Pool) -> Pool {
        let mut rem = pool;
        for i in 0..6 {
            rem[i] -= self.primary.fixed[i];
        }
        let mut need = self.primary.generic;
        // Preserve scarce colors when computing leftover for follow-ups.
        let mut order = [0usize, 1, 2, 3, 4, 5];
        order.sort_by_key(|&c| (if c == 5 { 0u8 } else { 1u8 }, self.scarcity[c], c));
        for &c in &order {
            if need == 0 {
                break;
            }
            let take = (rem[c] - self.primary.reserve[c]).max(0).min(need);
            rem[c] -= take;
            need -= take;
        }
        rem
    }

    fn consider_solution(
        &mut self,
        pool: Pool,
        counts: &[u8],
        steps: &[SolverStep],
        mut score: PlanScore,
        life_paid: i64,
    ) {
        let leftover = self.leftover_after_primary(pool);
        let (missed, fu_life) =
            self.evaluate_followup_cost(leftover, counts, life_paid, score.life_loss);
        score.missed_followup_weight = missed;
        score.followup_life_loss = fu_life;
        score.total_life_loss = score.life_loss.saturating_add(fu_life);
        let better = match &self.best {
            None => true,
            Some(prev) => score < prev.score,
        };
        if better {
            self.best = Some(SolverSolution {
                steps: steps.to_vec(),
                final_pool: pool,
                score,
            });
        }
    }

    fn should_prune(&self, score: PlanScore) -> bool {
        if let Some(best) = &self.best {
            // Only prune when follow-ups are empty or best already achieved
            // missed_followup_weight == 0. `followup_life_loss >= 0`, so
            // `total_life_loss >= score.life_loss` is always a sound lower bound.
            if !self.evaluate_followups
                || self.followups.is_empty()
                || best.score.missed_followup_weight == 0
            {
                let lb = PlanScore {
                    missed_followup_weight: 0,
                    total_life_loss: score.life_loss,
                    followup_life_loss: 0,
                    ..score
                };
                if lb >= best.score {
                    return true;
                }
            }
        }
        false
    }

    fn record_visit(&mut self, key: VisitKey, score: PlanScore) -> bool {
        if let Some(&prev) = self.visited.get(&key) {
            if prev <= score {
                return false;
            }
        }
        if self.visited.contains_key(&key) || self.visited.len() < MAX_VISITED {
            self.visited.insert(key, score);
        }
        true
    }

    /// Phase A: explore priced/consuming activations in canonical order, then
    /// transition to Phase B (unpriced remaining sources).
    fn visit_phase_a(
        &mut self,
        start_pos: usize,
        pool: Pool,
        counts: &mut [u8],
        steps: &mut Vec<SolverStep>,
        score: PlanScore,
        life_paid: i64,
    ) {
        self.visits += 1;
        if self.visits > self.visit_limit {
            self.budget_exceeded = true;
            return;
        }
        if self.should_prune(score) {
            return;
        }
        if self.primary.satisfied_by(pool) {
            self.consider_solution(pool, counts, steps, score, life_paid);
            // Still allow checking if activating a priced filter improves follow-ups
            // (e.g. Signet turning `{C}` into `{U}{B}` to preserve `{W}`), only if
            // we have follow-ups not yet satisfied.
            if self.best.as_ref().is_some_and(|b| {
                b.score.missed_followup_weight == 0 && b.score.followup_life_loss == 0
            }) || !self.evaluate_followups
                || self.followups.is_empty()
            {
                return;
            }
        }
        if !self.optimistic_reachable(pool, counts) {
            return;
        }
        let key = VisitKey {
            phase: 0,
            bucket_idx: start_pos,
            min_feeder: 0,
            counts: counts.to_vec(),
            pool,
            life_loss: score.life_loss,
            life_paid,
        };
        if !self.record_visit(key, score) {
            return;
        }

        // First try going straight to Phase B (no more priced activations).
        self.visit_phase_b(0, pool, counts, steps, score, life_paid);
        if self.budget_exceeded {
            return;
        }

        // Then try activating an available priced source from `start_pos` onward.
        // Because priced sources like Signet depend on mana ALREADY in pool,
        // if we currently can't pay a priced source we can also tap an unpriced
        // feeder first! For small commander boards, we try priced sources that
        // are currently payable, AND when a priced source is unpayable we allow
        // tapping one unpriced feeder into pool right before retrying Phase A.
        let mut any_priced_unpayable = false;
        for pos in start_pos..self.priced_indices.len() {
            let bi = self.priced_indices[pos];
            if counts[bi] == 0 {
                continue;
            }
            let bucket = &self.buckets[bi];
            let sid = bucket.source_ids[bucket.source_ids.len() - counts[bi] as usize];
            for (mi, mode) in bucket.modes.iter().enumerate() {
                let Some((fixed_p, generic_p)) = mode.price else {
                    continue;
                };
                let Some((next_score, next_life_paid)) =
                    self.advance_score(pool, score, life_paid, mode)
                else {
                    continue;
                };
                let payments = canonical_price_payments(
                    pool,
                    fixed_p,
                    generic_p,
                    self.required,
                    self.scarcity,
                );
                if payments.is_empty() {
                    any_priced_unpayable = true;
                    continue;
                }
                for payment in payments {
                    let mut next_pool = pool;
                    for c in 0..6 {
                        next_pool[c] = next_pool[c] - payment[c] + mode.gain[c];
                    }
                    counts[bi] -= 1;
                    steps.push(SolverStep {
                        source_id: sid,
                        mode_index: mi,
                        payment,
                    });
                    self.visit_phase_a(pos, next_pool, counts, steps, next_score, next_life_paid);
                    steps.pop();
                    counts[bi] += 1;
                    if self.budget_exceeded {
                        return;
                    }
                }
            }
        }

        // If a Signet/filter is waiting on mana to activate (e.g., Sol Ring -> Dimir Signet,
        // or 2x Forest -> {2}-priced filter), branch on activating unpriced feeders in
        // canonical order before re-trying priced sources.
        if any_priced_unpayable && !self.unpriced_indices.is_empty() {
            // Prioritize feeders that produce colorless/high net mana first.
            let mut feeders: Vec<(usize, usize, usize, i64, i64)> = Vec::new();
            for (f_pos, &bi) in self.unpriced_indices.iter().enumerate() {
                if counts[bi] == 0 {
                    continue;
                }
                let bucket = &self.buckets[bi];
                for (mi, mode) in bucket.modes.iter().enumerate() {
                    if mode.price.is_some() {
                        continue;
                    }
                    let c_bonus = if mode.gain[5] > 0 { 10 } else { 0 };
                    feeders.push((
                        f_pos,
                        bi,
                        mi,
                        c_bonus + mode.net_total_gain(),
                        -mode.life_loss,
                    ));
                }
            }
            feeders.sort_by(|a, b| (b.3, b.4).cmp(&(a.3, a.4)));
            for (f_pos, bi, mi, _, _) in feeders {
                let bucket = &self.buckets[bi];
                let mode = &bucket.modes[mi];
                let Some((next_score, next_life_paid)) =
                    self.advance_score(pool, score, life_paid, mode)
                else {
                    continue;
                };
                let sid = bucket.source_ids[bucket.source_ids.len() - counts[bi] as usize];
                let mut next_pool = pool;
                for c in 0..6 {
                    next_pool[c] += mode.gain[c];
                }
                counts[bi] -= 1;
                steps.push(SolverStep {
                    source_id: sid,
                    mode_index: mi,
                    payment: [0; 6],
                });
                // Re-enter Phase A only to attempt newly affordable priced sources (with multi-feeder retry).
                self.visit_phase_a_only_priced(
                    start_pos,
                    f_pos,
                    next_pool,
                    counts,
                    steps,
                    next_score,
                    next_life_paid,
                );
                steps.pop();
                counts[bi] += 1;
                if self.budget_exceeded {
                    return;
                }
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn visit_phase_a_only_priced(
        &mut self,
        start_pos: usize,
        min_feeder: usize,
        pool: Pool,
        counts: &mut [u8],
        steps: &mut Vec<SolverStep>,
        score: PlanScore,
        life_paid: i64,
    ) {
        self.visits += 1;
        if self.visits > self.visit_limit {
            self.budget_exceeded = true;
            return;
        }
        if self.should_prune(score) {
            return;
        }
        if !self.optimistic_reachable(pool, counts) {
            return;
        }
        let key = VisitKey {
            phase: 1,
            bucket_idx: start_pos,
            min_feeder,
            counts: counts.to_vec(),
            pool,
            life_loss: score.life_loss,
            life_paid,
        };
        if !self.record_visit(key, score) {
            return;
        }
        let mut any_priced_unpayable = false;
        for pos in start_pos..self.priced_indices.len() {
            let bi = self.priced_indices[pos];
            if counts[bi] == 0 {
                continue;
            }
            let bucket = &self.buckets[bi];
            let sid = bucket.source_ids[bucket.source_ids.len() - counts[bi] as usize];
            for (mi, mode) in bucket.modes.iter().enumerate() {
                let Some((fixed_p, generic_p)) = mode.price else {
                    continue;
                };
                let Some((next_score, next_life_paid)) =
                    self.advance_score(pool, score, life_paid, mode)
                else {
                    continue;
                };
                let payments = canonical_price_payments(
                    pool,
                    fixed_p,
                    generic_p,
                    self.required,
                    self.scarcity,
                );
                if payments.is_empty() {
                    any_priced_unpayable = true;
                    continue;
                }
                for payment in payments {
                    let mut next_pool = pool;
                    for c in 0..6 {
                        next_pool[c] = next_pool[c] - payment[c] + mode.gain[c];
                    }
                    counts[bi] -= 1;
                    steps.push(SolverStep {
                        source_id: sid,
                        mode_index: mi,
                        payment,
                    });
                    self.visit_phase_a(pos, next_pool, counts, steps, next_score, next_life_paid);
                    steps.pop();
                    counts[bi] += 1;
                    if self.budget_exceeded {
                        return;
                    }
                }
            }
        }
        // Multi-feeder retry: if a priced activation still cannot be paid (e.g., `{2}`
        // from empty pool needs two unpriced feeders), tap another feeder at or after
        // `min_feeder` (canonical nondecreasing order prevents duplicate permutations).
        if any_priced_unpayable && !self.primary.satisfied_by(pool) {
            for f_pos in min_feeder..self.unpriced_indices.len() {
                let bi = self.unpriced_indices[f_pos];
                if counts[bi] == 0 {
                    continue;
                }
                let bucket = &self.buckets[bi];
                let mode_count = bucket.modes.len();
                for mi in 0..mode_count {
                    let mode = &bucket.modes[mi];
                    if mode.price.is_some() {
                        continue;
                    }
                    let Some((next_score, next_life_paid)) =
                        self.advance_score(pool, score, life_paid, mode)
                    else {
                        continue;
                    };
                    let sid = bucket.source_ids[bucket.source_ids.len() - counts[bi] as usize];
                    let mut next_pool = pool;
                    for c in 0..6 {
                        next_pool[c] += mode.gain[c];
                    }
                    counts[bi] -= 1;
                    steps.push(SolverStep {
                        source_id: sid,
                        mode_index: mi,
                        payment: [0; 6],
                    });
                    self.visit_phase_a_only_priced(
                        start_pos,
                        f_pos,
                        next_pool,
                        counts,
                        steps,
                        next_score,
                        next_life_paid,
                    );
                    steps.pop();
                    counts[bi] += 1;
                    if self.budget_exceeded {
                        return;
                    }
                }
            }
        }
    }

    #[inline]
    fn remaining_fixed_deficit(&self, pool: Pool) -> Pool {
        let mut out = [0i64; 6];
        for i in 0..6 {
            out[i] = (self.required[i] - pool[i]).max(0);
        }
        out
    }

    fn advance_score(
        &self,
        pool: Pool,
        score: PlanScore,
        life_paid: i64,
        mode: &SolverMode,
    ) -> Option<(PlanScore, i64)> {
        let next_life_paid = life_paid.saturating_add(mode.life_payment_only);
        let next_life_loss = score.life_loss.saturating_add(mode.life_loss);
        if self.life_budget.is_some_and(|b| next_life_paid > b)
            || self.max_life_loss.is_some_and(|b| next_life_loss > b)
        {
            return None;
        }
        let needed_now = self.remaining_fixed_deficit(pool);
        let (waste, flex) = color_waste_and_flex(mode, needed_now, self.scarcity);
        Some((
            PlanScore {
                missed_followup_weight: 0,
                total_life_loss: next_life_loss,
                followup_life_loss: 0,
                life_loss: next_life_loss,
                consumed_sources: score.consumed_sources + u16::from(mode.consumed),
                activations: score.activations + 1,
                conditional_uses: score.conditional_uses + u16::from(mode.conditional),
                color_waste: score.color_waste.saturating_add(waste),
                flexibility_spent: score.flexibility_spent.saturating_add(flex),
            },
            next_life_paid,
        ))
    }

    /// Phase B: unpriced sources only, using symmetry collapsing (`0..=counts[bi]`)
    /// and flow feasibility pruning.
    fn visit_phase_b(
        &mut self,
        u_pos: usize,
        pool: Pool,
        counts: &mut [u8],
        steps: &mut Vec<SolverStep>,
        score: PlanScore,
        life_paid: i64,
    ) {
        self.visits += 1;
        if self.visits > self.visit_limit {
            self.budget_exceeded = true;
            return;
        }
        if self.should_prune(score) {
            return;
        }
        if self.primary.satisfied_by(pool) {
            self.consider_solution(pool, counts, steps, score, life_paid);
            return;
        }
        if u_pos >= self.unpriced_indices.len() {
            return;
        }
        if !self.optimistic_reachable(pool, counts) {
            return;
        }
        let key = VisitKey {
            phase: 2,
            bucket_idx: u_pos,
            min_feeder: 0,
            counts: counts.to_vec(),
            pool,
            life_loss: score.life_loss,
            life_paid,
        };
        if !self.record_visit(key, score) {
            return;
        }

        let bi = self.unpriced_indices[u_pos];
        let avail = counts[bi];
        if avail == 0 {
            self.visit_phase_b(u_pos + 1, pool, counts, steps, score, life_paid);
            return;
        }

        let bucket = &self.buckets[bi];
        let needed_now = self.remaining_fixed_deficit(pool);
        // Order modes best-first: lowest life, covers needed fixed pips, lowest flex/waste.
        let mut mode_order: Vec<(usize, i64, bool, u32, u32)> = bucket
            .modes
            .iter()
            .enumerate()
            .filter(|(_, m)| m.price.is_none())
            .map(|(mi, m)| {
                let covers = (0..6).any(|c| m.gain[c] > 0 && needed_now[c] > 0);
                let (w, f) = color_waste_and_flex(m, needed_now, self.scarcity);
                (mi, m.life_loss, covers, w, f)
            })
            .collect();
        mode_order.sort_by_key(|&(_, life, covers, w, f)| (life, !covers, f, w));

        // Option 1: use 0 from this bucket first (or after best modes? Trying best
        // modes first finds optimal solutions quickly to tighten B&B pruning!).
        for (mi, _, _, _, _) in mode_order {
            let mode = &bucket.modes[mi];
            let Some((next_score, next_life_paid)) =
                self.advance_score(pool, score, life_paid, mode)
            else {
                continue;
            };
            let sid = bucket.source_ids[bucket.source_ids.len() - avail as usize];
            let mut next_pool = pool;
            for c in 0..6 {
                next_pool[c] += mode.gain[c];
            }
            counts[bi] -= 1;
            steps.push(SolverStep {
                source_id: sid,
                mode_index: mi,
                payment: [0; 6],
            });
            // Stay on same bucket if more identical sources remain (symmetry collapse:
            // advancing only when we stop picking from this bucket avoids permutations).
            self.visit_phase_b(u_pos, next_pool, counts, steps, next_score, next_life_paid);
            steps.pop();
            counts[bi] += 1;
            if self.budget_exceeded {
                return;
            }
        }
        // Skip remaining sources in this bucket.
        self.visit_phase_b(u_pos + 1, pool, counts, steps, score, life_paid);
    }
}

#[allow(clippy::too_many_arguments)]
fn solve_inner_report(
    pool: Pool,
    sources: &[SolverSource],
    primary: SolverDemand,
    followups: &[FollowupDemand],
    scarcity: [u32; 6],
    life_budget: Option<i64>,
    max_life_loss: Option<i64>,
    visit_limit: usize,
    evaluate_followups: bool,
) -> SolverReport {
    let Some(required) = primary.required_with_reserve() else {
        return SolverReport {
            status: SolverStatus::Unpayable,
            solution: None,
            visits: 0,
            budget_exceeded: false,
        };
    };
    let buckets = build_buckets(sources);
    let mut priced_indices = Vec::new();
    let mut unpriced_indices = Vec::new();
    for (i, b) in buckets.iter().enumerate() {
        if b.has_priced {
            priced_indices.push(i);
        } else {
            unpriced_indices.push(i);
        }
    }
    // Order unpriced buckets: pure colorless / low flexibility & low life first!
    unpriced_indices.sort_by_key(|&i| {
        let b = &buckets[i];
        let min_life = b.min_life_per_mana;
        let min_flex = b
            .modes
            .iter()
            .map(|m| m.flexibility_cost)
            .min()
            .unwrap_or(0);
        let max_gain = b.max_net_gain;
        (min_life, min_flex, -max_gain, b.class_id)
    });

    let mut counts: Vec<u8> = buckets
        .iter()
        .map(|b| b.source_ids.len().min(u8::MAX as usize) as u8)
        .collect();
    let mut ctx = SolverCtx {
        buckets: &buckets,
        priced_indices,
        unpriced_indices,
        primary,
        required,
        followups,
        scarcity,
        life_budget,
        max_life_loss,
        visit_limit,
        visits: 0,
        budget_exceeded: false,
        followup_budget_exceeded: Cell::new(false),
        visited: HashMap::new(),
        best: None,
        evaluate_followups,
    };
    let mut steps = Vec::new();
    if ctx.priced_indices.is_empty() {
        ctx.visit_phase_b(0, pool, &mut counts, &mut steps, PlanScore::ZERO, 0);
    } else {
        ctx.visit_phase_a(0, pool, &mut counts, &mut steps, PlanScore::ZERO, 0);
    }
    let truncated = ctx.budget_exceeded || ctx.followup_budget_exceeded.get();
    let status = match (&ctx.best, truncated) {
        (Some(_), false) => SolverStatus::Optimal,
        (Some(_), true) => SolverStatus::BoundedIncumbent,
        (None, true) => SolverStatus::BudgetExceeded,
        (None, false) => SolverStatus::Unpayable,
    };
    SolverReport {
        status,
        solution: ctx.best,
        visits: ctx.visits,
        budget_exceeded: truncated,
    }
}

#[allow(clippy::too_many_arguments)]
pub fn solve_mana_plan_with_visit_limit(
    pool: Pool,
    sources: &[SolverSource],
    primary: SolverDemand,
    followups: &[FollowupDemand],
    scarcity: [u32; 6],
    life_budget: Option<i64>,
    max_life_loss: Option<i64>,
    visit_limit: usize,
) -> SolverReport {
    solve_inner_report(
        pool,
        sources,
        primary,
        followups,
        scarcity,
        life_budget,
        max_life_loss,
        visit_limit,
        true,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn solve_mana_plan_with_report(
    pool: Pool,
    sources: &[SolverSource],
    primary: SolverDemand,
    followups: &[FollowupDemand],
    scarcity: [u32; 6],
    life_budget: Option<i64>,
    max_life_loss: Option<i64>,
) -> SolverReport {
    solve_mana_plan_with_visit_limit(
        pool,
        sources,
        primary,
        followups,
        scarcity,
        life_budget,
        max_life_loss,
        VISIT_LIMIT,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn solve_mana_plan(
    pool: Pool,
    sources: &[SolverSource],
    primary: SolverDemand,
    followups: &[FollowupDemand],
    scarcity: [u32; 6],
    life_budget: Option<i64>,
    max_life_loss: Option<i64>,
) -> SolverOutcome {
    solve_mana_plan_with_report(
        pool,
        sources,
        primary,
        followups,
        scarcity,
        life_budget,
        max_life_loss,
    )
    .into_outcome()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn basic_land(id: u16, class_id: u16, color: usize) -> SolverSource {
        let mut gain = [0i64; 6];
        gain[color] = 1;
        SolverSource {
            id,
            ref_rank: u32::from(id),
            class_id,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![SolverMode {
                gain,
                snow_gain: [0; 6],
                price: None,
                life_loss: 0,
                life_payment_only: 0,
                consumed: false,
                conditional: false,
                flexibility_cost: SolverMode::default_flexibility_cost(gain, 1),
            }],
        }
    }

    fn painland(id: u16, class_id: u16, c1: usize, c2: usize) -> SolverSource {
        let mut g_c = [0i64; 6];
        g_c[5] = 1;
        let mut g_1 = [0i64; 6];
        g_1[c1] = 1;
        let mut g_2 = [0i64; 6];
        g_2[c2] = 1;
        SolverSource {
            id,
            ref_rank: u32::from(id),
            class_id,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![
                SolverMode {
                    gain: g_c,
                    snow_gain: [0; 6],
                    price: None,
                    life_loss: 0,
                    life_payment_only: 0,
                    consumed: false,
                    conditional: false,
                    flexibility_cost: 0,
                },
                SolverMode {
                    gain: g_1,
                    snow_gain: [0; 6],
                    price: None,
                    life_loss: 1,
                    life_payment_only: 0,
                    consumed: false,
                    conditional: false,
                    flexibility_cost: 6,
                },
                SolverMode {
                    gain: g_2,
                    snow_gain: [0; 6],
                    price: None,
                    life_loss: 1,
                    life_payment_only: 0,
                    consumed: false,
                    conditional: false,
                    flexibility_cost: 6,
                },
            ],
        }
    }

    fn sol_ring(id: u16) -> SolverSource {
        SolverSource {
            id,
            ref_rank: u32::from(id),
            class_id: 100,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![SolverMode {
                gain: [0, 0, 0, 0, 0, 2],
                snow_gain: [0; 6],
                price: None,
                life_loss: 0,
                life_payment_only: 0,
                consumed: false,
                conditional: false,
                flexibility_cost: 0,
            }],
        }
    }

    fn dimir_signet(id: u16) -> SolverSource {
        SolverSource {
            id,
            ref_rank: u32::from(id),
            class_id: 200,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![SolverMode {
                gain: [0, 1, 1, 0, 0, 0],
                snow_gain: [0; 6],
                price: Some(([0; 6], 1)),
                life_loss: 0,
                life_payment_only: 0,
                consumed: false,
                conditional: false,
                flexibility_cost: 1,
            }],
        }
    }

    #[test]
    fn painland_for_colorless_beats_island_for_generic() {
        let sources = vec![basic_land(0, 1, 1), painland(1, 2, 0, 1)];
        let demand = SolverDemand {
            fixed: [0; 6],
            generic: 1,
            reserve: [0; 6],
        };
        let scarcity = [2, 2, 2, 2, 2, 0];
        let out = solve_mana_plan([0; 6], &sources, demand, &[], scarcity, None, None);
        let SolverOutcome::Optimal(sol) = out else {
            panic!("expected optimal solution, got {out:?}");
        };
        assert_eq!(sol.score.life_loss, 0);
        assert_eq!(sol.steps.len(), 1);
        assert_eq!(
            sol.steps[0].source_id, 1,
            "must tap Adarkar Wastes for {{C}}"
        );
        assert_eq!(sol.final_pool, [0, 0, 0, 0, 0, 1]);
    }

    #[test]
    fn dimir_signet_preserves_white_and_black_for_extort() {
        // Plains (W), Swamp (B), Sol Ring (CC), Dimir Signet ({1}: UB).
        // Cast {1}{U} while preserving Extort ({W} OR {B}).
        let sources = vec![
            basic_land(0, 1, 0), // Plains
            basic_land(1, 2, 2), // Swamp
            sol_ring(2),
            dimir_signet(3),
        ];
        let primary = SolverDemand {
            fixed: [0, 1, 0, 0, 0, 0],
            generic: 1,
            reserve: [0; 6],
        };
        let extort = FollowupDemand {
            weight: 10,
            options: vec![
                SolverDemand {
                    fixed: [1, 0, 0, 0, 0, 0],
                    generic: 0,
                    reserve: [0; 6],
                },
                SolverDemand {
                    fixed: [0, 0, 1, 0, 0, 0],
                    generic: 0,
                    reserve: [0; 6],
                },
            ],
        };
        let scarcity = [5, 2, 3, 1, 1, 0];
        let out = solve_mana_plan([0; 6], &sources, primary, &[extort], scarcity, None, None);
        let SolverOutcome::Optimal(sol) = out else {
            panic!("expected optimal solution, got {out:?}");
        };
        assert_eq!(sol.score.missed_followup_weight, 0);
        assert_eq!(sol.score.life_loss, 0);
        // Should use Sol Ring -> Dimir Signet (spending {C}), leaving Plains & Swamp untouched AND {B} floating!
        let ids: Vec<u16> = sol.steps.iter().map(|s| s.source_id).collect();
        assert_eq!(
            ids,
            vec![2, 3],
            "expected Sol Ring -> Dimir Signet, got {ids:?}"
        );
    }

    #[test]
    fn flow_feasibility_detects_hall_violation() {
        // Need {W}{W}{U}, only two W/U duals available.
        let buckets = vec![(0b000011u8, 2)];
        assert!(!can_cover_fixed_deficits_flow([2, 1, 0, 0, 0, 0], &buckets));
        let buckets_ok = vec![(0b000011u8, 3)];
        assert!(can_cover_fixed_deficits_flow(
            [2, 1, 0, 0, 0, 0],
            &buckets_ok
        ));
    }

    #[test]
    fn twenty_treasures_symmetry_collapses_instantly() {
        let mut sources = Vec::new();
        for i in 0..20u16 {
            let mut modes = Vec::new();
            for c in 0..5 {
                let mut g = [0i64; 6];
                g[c] = 1;
                modes.push(SolverMode {
                    gain: g,
                    snow_gain: [0; 6],
                    price: None,
                    life_loss: 0,
                    life_payment_only: 0,
                    consumed: true,
                    conditional: false,
                    flexibility_cost: 6,
                });
            }
            sources.push(SolverSource {
                id: i,
                ref_rank: u32::from(i),
                class_id: 50,
                snow: false,
                treasure: false,
                consumed_matters: false,
                modes,
            });
        }
        let demand = SolverDemand {
            fixed: [1, 1, 1, 1, 1, 0],
            generic: 3,
            reserve: [0; 6],
        };
        let out = solve_mana_plan([0; 6], &sources, demand, &[], [1; 6], None, None);
        let SolverOutcome::Optimal(sol) = out else {
            panic!("expected optimal solution, got {out:?}");
        };
        assert_eq!(sol.steps.len(), 8);
        assert_eq!(sol.score.consumed_sources, 8);
    }

    #[test]
    fn shark_typhoon_with_extort_and_painland() {
        // Adarkar Wastes ({C}:0, {W}:1, {U}:1), 2x Island ({U}:0), Plains ({W}:0),
        // Sol Ring ({C}{C}), Dimir Signet ({1}: {U}{B}) -> 7 total mana.
        // Shark Typhoon = {5}{U}; Extort = {W} OR {B}.
        let sources = vec![
            basic_land(0, 1, 0),  // Plains
            basic_land(1, 2, 1),  // Island
            basic_land(5, 2, 1),  // Island
            painland(2, 3, 0, 1), // Adarkar Wastes
            sol_ring(3),
            dimir_signet(4),
        ];
        let primary = SolverDemand {
            fixed: [0, 1, 0, 0, 0, 0],
            generic: 5,
            reserve: [0; 6],
        };
        let extort = FollowupDemand {
            weight: 10,
            options: vec![
                SolverDemand {
                    fixed: [1, 0, 0, 0, 0, 0],
                    generic: 0,
                    reserve: [0; 6],
                },
                SolverDemand {
                    fixed: [0, 0, 1, 0, 0, 0],
                    generic: 0,
                    reserve: [0; 6],
                },
            ],
        };
        let scarcity = [4, 2, 3, 1, 1, 0];
        let out = solve_mana_plan([0; 6], &sources, primary, &[extort], scarcity, None, None);
        let SolverOutcome::Optimal(sol) = out else {
            panic!("expected optimal solution, got {out:?}");
        };
        assert_eq!(sol.score.missed_followup_weight, 0);
        assert_eq!(sol.score.life_loss, 0);
    }

    #[test]
    fn visit_key_distinguishes_life_paid_under_life_budget() {
        // Two sources both cost 1 life_loss: source 0 is damage (life_payment_only=0),
        // source 1 is pay_life (life_payment_only=1). A third source requires life_payment_only=1.
        // With life_budget=1, reaching the same pool with life_paid=0 allows paying the final
        // pay_life source, whereas life_paid=1 does not.
        let dmg_g = SolverSource {
            id: 0,
            ref_rank: 0,
            class_id: 1,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![SolverMode {
                gain: [0, 0, 0, 0, 1, 0],
                snow_gain: [0; 6],
                price: None,
                life_loss: 1,
                life_payment_only: 0,
                consumed: false,
                conditional: false,
                flexibility_cost: 2,
            }],
        };
        let pay_g = SolverSource {
            id: 1,
            ref_rank: 1,
            class_id: 2,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![SolverMode {
                gain: [0, 0, 0, 0, 1, 0],
                snow_gain: [0; 6],
                price: None,
                life_loss: 1,
                life_payment_only: 1,
                consumed: false,
                conditional: false,
                flexibility_cost: 2,
            }],
        };
        let pay_u = SolverSource {
            id: 2,
            ref_rank: 2,
            class_id: 3,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![SolverMode {
                gain: [0, 1, 0, 0, 0, 0],
                snow_gain: [0; 6],
                price: None,
                life_loss: 1,
                life_payment_only: 1,
                consumed: false,
                conditional: false,
                flexibility_cost: 2,
            }],
        };
        // Both dmg_g and pay_g produce {G}, put pay_g first so it is visited first.
        let sources = vec![pay_g, dmg_g, pay_u];
        let demand = SolverDemand {
            fixed: [0, 1, 0, 0, 1, 0],
            generic: 0,
            reserve: [0; 6],
        };
        let out = solve_mana_plan([0; 6], &sources, demand, &[], [2; 6], Some(1), None);
        let SolverOutcome::Optimal(sol) = out else {
            panic!("expected optimal solution using damage source + pay_life source, got {out:?}");
        };
        let ids: Vec<u16> = sol.steps.iter().map(|s| s.source_id).collect();
        assert!(
            ids.contains(&0),
            "must use damage source (id 0), got {ids:?}"
        );
        assert!(
            ids.contains(&2),
            "must use pay_u source (id 2), got {ids:?}"
        );
    }

    #[test]
    fn followup_respects_remaining_life_budget_and_max_life_loss() {
        // Primary needs {G} via either free Forest (0 life) or pay_life land (2 life).
        // Follow-up needs {U} via pay_life land (2 life).
        // With life_budget=2, only the free Forest primary leaves budget for the follow-up.
        let free_g = basic_land(0, 1, 4);
        let paid_g = SolverSource {
            id: 1,
            ref_rank: 1,
            class_id: 2,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![SolverMode {
                gain: [0, 0, 0, 0, 1, 0],
                snow_gain: [0; 6],
                price: None,
                life_loss: 2,
                life_payment_only: 2,
                consumed: false,
                conditional: false,
                flexibility_cost: 0,
            }],
        };
        let paid_u = SolverSource {
            id: 2,
            ref_rank: 2,
            class_id: 3,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![SolverMode {
                gain: [0, 1, 0, 0, 0, 0],
                snow_gain: [0; 6],
                price: None,
                life_loss: 2,
                life_payment_only: 2,
                consumed: false,
                conditional: false,
                flexibility_cost: 0,
            }],
        };
        let primary = SolverDemand {
            fixed: [0, 0, 0, 0, 1, 0],
            generic: 0,
            reserve: [0; 6],
        };
        let followup = FollowupDemand {
            weight: 10,
            options: vec![SolverDemand {
                fixed: [0, 1, 0, 0, 0, 0],
                generic: 0,
                reserve: [0; 6],
            }],
        };
        // With life_budget=1, neither primary's leftover can pay paid_u (2 life).
        let out_tight = solve_mana_plan(
            [0; 6],
            &[paid_g.clone(), paid_u.clone()],
            primary,
            &[followup.clone()],
            [2; 6],
            Some(2),
            None,
        );
        let SolverOutcome::Optimal(sol_tight) = out_tight else {
            panic!("expected optimal solution, got {out_tight:?}");
        };
        assert_eq!(
            sol_tight.score.missed_followup_weight, 10,
            "spent all 2 life_budget on primary, so follow-up must be missed"
        );

        // With max_life_loss=2, paid_g + paid_u exceeds max_life_loss=2 so follow-up must be missed.
        let out_dmg = solve_mana_plan(
            [0; 6],
            &[paid_g, paid_u.clone()],
            primary,
            &[followup.clone()],
            [2; 6],
            None,
            Some(2),
        );
        let SolverOutcome::Optimal(sol_dmg) = out_dmg else {
            panic!("expected optimal solution, got {out_dmg:?}");
        };
        assert_eq!(sol_dmg.score.missed_followup_weight, 10);

        // With free_g available and life_budget=2, follow-up stays payable!
        let out_ok = solve_mana_plan(
            [0; 6],
            &[free_g, paid_u],
            primary,
            &[followup],
            [2; 6],
            Some(2),
            Some(2),
        );
        let SolverOutcome::Optimal(sol_ok) = out_ok else {
            panic!("expected optimal solution, got {out_ok:?}");
        };
        assert_eq!(sol_ok.score.missed_followup_weight, 0);
    }

    #[test]
    fn canonical_price_payments_generates_distinct_pairs_for_generic_two() {
        // Pool {W:1, U:1, B:1}, price generic=2. Must include all 3 pairs: {W,U}, {W,B}, {U,B}.
        let pool = [1, 1, 1, 0, 0, 0];
        let payments = canonical_price_payments(pool, [0; 6], 2, [0; 6], [2, 2, 2, 2, 2, 0]);
        assert!(
            payments.contains(&[1, 1, 0, 0, 0, 0]),
            "missing W+U in {payments:?}"
        );
        assert!(
            payments.contains(&[1, 0, 1, 0, 0, 0]),
            "missing W+B in {payments:?}"
        );
        assert!(
            payments.contains(&[0, 1, 1, 0, 0, 0]),
            "missing U+B in {payments:?}"
        );
        assert_eq!(payments.len(), 3);
        assert_eq!(
            payments,
            [[1, 1, 0, 0, 0, 0], [1, 0, 1, 0, 0, 0], [0, 1, 1, 0, 0, 0]]
        );
    }

    #[test]
    fn canonical_price_payments_keep_protected_greedy_pick_before_alternatives() {
        let pool = [2, 1, 0, 0, 0, 1];
        let protect = [0, 0, 0, 0, 0, 1];
        let scarcity = [2, 1, 0, 0, 0, 0];
        assert_eq!(
            canonical_price_payments(pool, [0; 6], 1, protect, scarcity),
            [[0, 1, 0, 0, 0, 0], [0, 0, 0, 0, 0, 1], [1, 0, 0, 0, 0, 0]]
        );
        assert_eq!(
            canonical_price_payments(pool, [0; 6], 2, protect, scarcity),
            [
                [1, 1, 0, 0, 0, 0],
                [2, 0, 0, 0, 0, 0],
                [0, 1, 0, 0, 0, 1],
                [1, 0, 0, 0, 0, 1],
            ]
        );
    }

    #[test]
    fn multi_feeder_unlocks_generic_two_priced_source_from_empty_pool() {
        // Two Forests + `{2}: {U}{B}{R}` filter from empty pool, need {U}{B}.
        let filter = SolverSource {
            id: 2,
            ref_rank: 2,
            class_id: 300,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![SolverMode {
                gain: [0, 1, 1, 1, 0, 0],
                snow_gain: [0; 6],
                price: Some(([0; 6], 2)),
                life_loss: 0,
                life_payment_only: 0,
                consumed: false,
                conditional: false,
                flexibility_cost: 0,
            }],
        };
        let sources = vec![basic_land(0, 1, 4), basic_land(1, 1, 4), filter];
        let demand = SolverDemand {
            fixed: [0, 1, 1, 0, 0, 0],
            generic: 0,
            reserve: [0; 6],
        };
        let out = solve_mana_plan([0; 6], &sources, demand, &[], [2; 6], None, None);
        let SolverOutcome::Optimal(sol) = out else {
            panic!("expected optimal solution using 2 feeders -> {{2}}-priced source, got {out:?}");
        };
        assert_eq!(sol.steps.len(), 3);
        assert_eq!(sol.steps[2].source_id, 2);
        assert_eq!(sol.steps[2].payment, [0, 0, 0, 0, 2, 0]);
    }

    #[test]
    fn followup_prefers_pain_free_followup_when_total_life_loss_ties() {
        // Pathway (0-life {G}), Bog ({B}), Takenuma ({B}), Peatland (1-life {B} or {G}),
        // Twilight Mire ({C} or {B/G}: {BB}/{BG}/{GG}). Cast {2}{G}{G} with {G} follow-up.
        // Leaving Pathway open has total_life_loss=1 (imm=1, fu=0), beating leaving Peatland
        // open which also has total_life_loss=1 (imm=0, fu=1).
        let pathway = basic_land(0, 1, 4); // {G} 0-life
        let bog = basic_land(1, 2, 2); // {B}
        let peatland = SolverSource {
            id: 2,
            ref_rank: 2,
            class_id: 3,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![
                SolverMode {
                    gain: [0, 0, 1, 0, 0, 0],
                    snow_gain: [0; 6],
                    price: None,
                    life_loss: 1,
                    life_payment_only: 1,
                    consumed: false,
                    conditional: false,
                    flexibility_cost: 6,
                },
                SolverMode {
                    gain: [0, 0, 0, 0, 1, 0],
                    snow_gain: [0; 6],
                    price: None,
                    life_loss: 1,
                    life_payment_only: 1,
                    consumed: false,
                    conditional: false,
                    flexibility_cost: 6,
                },
            ],
        };
        let takenuma = basic_land(3, 4, 2); // {B}
        let mire = SolverSource {
            id: 4,
            ref_rank: 4,
            class_id: 5,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![
                SolverMode {
                    gain: [0, 0, 0, 0, 2, 0],
                    snow_gain: [0; 6],
                    price: Some(([0, 0, 1, 0, 0, 0], 0)),
                    life_loss: 0,
                    life_payment_only: 0,
                    consumed: false,
                    conditional: false,
                    flexibility_cost: 6,
                },
                SolverMode {
                    gain: [0, 0, 1, 0, 1, 0],
                    snow_gain: [0; 6],
                    price: Some(([0, 0, 1, 0, 0, 0], 0)),
                    life_loss: 0,
                    life_payment_only: 0,
                    consumed: false,
                    conditional: false,
                    flexibility_cost: 6,
                },
            ],
        };
        let sources = vec![pathway, bog, mire, peatland, takenuma];
        let primary = SolverDemand {
            fixed: [0, 0, 0, 0, 2, 0],
            generic: 2,
            reserve: [0; 6],
        };
        let followup = FollowupDemand {
            weight: 8,
            options: vec![SolverDemand {
                fixed: [0, 0, 0, 0, 1, 0],
                generic: 0,
                reserve: [0; 6],
            }],
        };
        let out = solve_mana_plan(
            [0; 6],
            &sources,
            primary,
            &[followup],
            [2, 2, 2, 2, 4, 0],
            None,
            None,
        );
        let SolverOutcome::Optimal(sol) = out else {
            panic!("expected optimal solution, got {out:?}");
        };
        let ids: Vec<u16> = sol.steps.iter().map(|s| s.source_id).collect();
        assert!(
            !ids.contains(&0),
            "pathway (id 0) must stay untapped, got {ids:?}"
        );
        assert!(
            ids.contains(&2),
            "peatland (id 2) must be tapped, got {ids:?}"
        );
        assert!(ids.contains(&4), "mire (id 4) must be tapped, got {ids:?}");
        assert_eq!(sol.score.followup_life_loss, 0);
        assert_eq!(sol.score.life_loss, 1);
        assert_eq!(sol.score.total_life_loss, 1);
    }

    #[test]
    fn visit_cap_with_incumbent_reports_bounded_incumbent_not_optimal() {
        // Two sources where the first-visited branch satisfies primary immediately
        // (painland paying 1 life for {G}) while a better 0-life branch (Forest)
        // lies behind it. Capping visits after finding the first incumbent must
        // report `BoundedIncumbent` (and `BudgetExceeded` on legacy `SolverOutcome`),
        // never `Optimal`.
        let sources = vec![
            painland(0, 1, 0, 4),
            basic_land(1, 2, 4),
        ];
        let demand = SolverDemand {
            fixed: [0, 0, 0, 0, 1, 0],
            generic: 0,
            reserve: [0; 6],
        };
        let report = solve_mana_plan_with_visit_limit(
            [0; 6],
            &sources,
            demand,
            &[],
            [2; 6],
            None,
            None,
            4,
        );
        assert_eq!(report.status, SolverStatus::BoundedIncumbent);
        assert!(report.budget_exceeded);
        assert!(report.has_incumbent());
        assert!(!report.is_optimal());
        assert_eq!(report.into_outcome(), SolverOutcome::BudgetExceeded);

        let unpayable_cap = solve_mana_plan_with_visit_limit(
            [0; 6],
            &sources,
            demand,
            &[],
            [2; 6],
            None,
            None,
            1,
        );
        assert_eq!(unpayable_cap.status, SolverStatus::BudgetExceeded);
        assert!(!unpayable_cap.has_incumbent());
        assert_eq!(unpayable_cap.into_outcome(), SolverOutcome::BudgetExceeded);
    }
}
