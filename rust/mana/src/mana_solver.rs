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
use std::collections::{BTreeMap, HashMap};

use crate::mana_search::{
    Pool, checked_add_pools, checked_sub_pools, is_nonnegative_pool, pool_color_mask,
    pool_satisfies_demand, pool_satisfies_snow_demand, pool_sum_i128,
};

pub const MANA_SOLVER_ABI: u32 = 1;
pub const MAX_VISITED: usize = 65_536;
pub const VISIT_LIMIT: usize = 250_000;
pub const MAX_COST_BRANCHES: usize = 256;
pub const MAX_ASSIST_BRANCHES: usize = 256;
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
        let gain_sum = pool_sum_i128(self.gain);
        let price_sum = self
            .price
            .map(|(fixed, generic)| pool_sum_i128(fixed) + i128::from(generic))
            .unwrap_or(0);
        (gain_sum - price_sum).clamp(i64::MIN as i128, i64::MAX as i128) as i64
    }

    pub fn color_bits(&self) -> u8 {
        pool_color_mask(self.gain)
    }

    pub fn effective_snow_gain(&self, source_snow: bool) -> Pool {
        if self.snow_gain != [0; 6] {
            self.snow_gain
        } else if source_snow {
            self.gain
        } else {
            [0; 6]
        }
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

    pub fn checked_total_required(&self) -> Option<i64> {
        let total =
            pool_sum_i128(self.fixed) + pool_sum_i128(self.reserve) + i128::from(self.generic);
        i64::try_from(total).ok()
    }

    pub fn total_required(&self) -> i64 {
        let total =
            pool_sum_i128(self.fixed) + pool_sum_i128(self.reserve) + i128::from(self.generic);
        total.clamp(i64::MIN as i128, i64::MAX as i128) as i64
    }

    pub fn satisfied_by(&self, pool: Pool) -> bool {
        pool_satisfies_demand(pool, self.fixed, self.reserve, self.generic)
    }

    pub fn satisfied_by_with_snow(&self, pool: Pool, snow_pool: Pool, snow_required: i64) -> bool {
        pool_satisfies_snow_demand(
            pool,
            snow_pool,
            self.fixed,
            self.reserve,
            self.generic,
            snow_required,
        )
        .unwrap_or(false)
    }
}

/// Symbolic mana pip supporting colored, colorless (`{C}`), snow (`{S}`),
/// hybrid (`{W/U}`), 2-brid (`{2/W}`), Phyrexian (`{U/P}`), and hybrid
/// Phyrexian (`{W/U/P}`) costs. Color indices are `0..=4` for W, U, B, R, G.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Ord, PartialOrd)]
pub enum ManaPip {
    Color(u8),
    Colorless,
    Snow,
    Hybrid(u8, u8),
    Twobrid(u8),
    Phyrexian(u8),
    HybridPhyrexian(u8, u8),
}

impl ManaPip {
    pub fn validate(self) -> bool {
        match self {
            Self::Color(c) | Self::Twobrid(c) | Self::Phyrexian(c) => c < 5,
            Self::Colorless | Self::Snow => true,
            Self::Hybrid(a, b) | Self::HybridPhyrexian(a, b) => a < 5 && b < 5 && a != b,
        }
    }

    fn parse_color_token(token: &str) -> Option<u8> {
        match token {
            "W" => Some(0),
            "U" => Some(1),
            "B" => Some(2),
            "R" => Some(3),
            "G" => Some(4),
            _ => None,
        }
    }

    /// Parses a single MTG mana symbol such as `"{W/U}"`, `"{2/W}"`, `"{U/P}"`,
    /// `"{W/U/P}"`, `"{S}"`, or `"{C}"` (with or without outer braces).
    pub fn parse(symbol: &str) -> Option<Self> {
        let trimmed = symbol.trim();
        let inner = trimmed
            .strip_prefix('{')
            .and_then(|s| s.strip_suffix('}'))
            .unwrap_or(trimmed);
        let upper = inner.to_ascii_uppercase();
        let parts: Vec<&str> = upper.split('/').collect();
        let pip = match parts.as_slice() {
            ["C"] => Self::Colorless,
            ["S"] => Self::Snow,
            [c] => Self::Color(Self::parse_color_token(c)?),
            ["2", c] => Self::Twobrid(Self::parse_color_token(c)?),
            [c, "P"] => Self::Phyrexian(Self::parse_color_token(c)?),
            [a, b] => Self::Hybrid(Self::parse_color_token(a)?, Self::parse_color_token(b)?),
            [a, b, "P"] => {
                Self::HybridPhyrexian(Self::parse_color_token(a)?, Self::parse_color_token(b)?)
            }
            _ => return None,
        };
        pip.validate().then_some(pip)
    }
}

/// Non-mana cost-payment assist keyword (CR 702.51, 702.66, 702.126).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd, Hash)]
pub enum CostAssistKind {
    /// Taps a creature to pay `{1}` or one pip of one of its WUBRG colors.
    Convoke,
    /// Exiles a card from the payer's graveyard to pay `{1}` generic only.
    Delve,
    /// Taps an artifact to pay `{1}` generic only.
    Improvise,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CostAssistSource {
    pub id: u16,
    pub kind: CostAssistKind,
    /// WUBRG bitmask (`0..=4`). Only consulted for `Convoke`.
    pub color_mask: u8,
    /// Deterministic tie-break preference penalty (lower is preferred).
    pub penalty: u32,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd, Hash)]
pub struct CostAssistStep {
    pub source_id: u16,
    pub kind: CostAssistKind,
    /// `Some(0..=4)` when Convoke pays a colored pip; `None` for `{1}` generic.
    pub paid_color: Option<u8>,
}

/// Full mana cost descriptor supporting hybrid, 2-brid, Phyrexian, snow,
/// colorless, and optional Convoke/Delve/Improvise cost assistance.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct ComplexManaCost {
    pub fixed: Pool,
    pub generic: i64,
    pub snow: i64,
    pub reserve: Pool,
    pub pips: Vec<ManaPip>,
    pub allow_convoke: bool,
    pub allow_delve: bool,
    pub allow_improvise: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ComplexManaSolution {
    pub solver: SolverSolution,
    pub assists: Vec<CostAssistStep>,
    pub phyrexian_life: i64,
    pub assist_penalty: u32,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ComplexManaReport {
    pub status: SolverStatus,
    pub solution: Option<ComplexManaSolution>,
    pub visits: usize,
    pub branches_explored: usize,
    pub budget_exceeded: bool,
}

impl ComplexManaReport {
    pub fn is_optimal(&self) -> bool {
        self.status == SolverStatus::Optimal
    }

    pub fn has_incumbent(&self) -> bool {
        self.solution.is_some()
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
                    self.cap[ei ^ 1] = self.cap[ei ^ 1].saturating_add(tr);
                    total = total.saturating_add(tr);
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
                flow = flow.saturating_add(pushed);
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
    if deficit.iter().any(|&d| d < 0) {
        return false;
    }
    let total_need = pool_sum_i128(deficit);
    if total_need == 0 {
        return true;
    }
    if total_need > i64::MAX as i128 {
        // Sound conservative over-approximation when demand exceeds i64 Dinic edges.
        return true;
    }
    if buckets.len() > MAX_FLOW_BUCKETS {
        let mut cap = 0i128;
        let mut mask = 0u8;
        for &(m, c) in buckets {
            if c > 0 {
                cap += i128::from(c);
                mask |= m;
            }
        }
        if cap < total_need {
            return false;
        }
        return (0..6).all(|i| deficit[i] == 0 || (mask & (1 << i)) != 0);
    }
    // A single missing color only needs a count. For two, the per-color
    // capacities and the union capacity are the three possible bottlenecks.
    // Keep the original approximation above for oversized inputs.
    let mut required = 0u8;
    for (i, &n) in deficit.iter().enumerate() {
        if n > 0 {
            required |= 1 << i;
        }
    }
    if required.count_ones() <= 2 {
        let first = required.trailing_zeros() as usize;
        let second = (7 - required.leading_zeros()) as usize;
        let (mut a, mut b, mut either) = (0i128, 0i128, 0i128);
        for &(mask, count) in buckets {
            if count <= 0 || mask & required == 0 {
                continue;
            }
            let n = i128::from(count);
            either += n;
            if mask & (1 << first) != 0 {
                a += n;
            }
            if mask & (1 << second) != 0 {
                b += n;
            }
        }
        return a >= i128::from(deficit[first])
            && b >= i128::from(deficit[second])
            && either >= total_need;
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
    i128::from(dinic.max_flow(src, sink)) >= total_need
}

/// Collapses interchangeable sources into buckets keyed by structural class.
#[derive(Clone, Debug)]
struct CollapsedBucket {
    class_id: u16,
    source_ids: Vec<u16>,
    modes: Vec<SolverMode>,
    snow: bool,
    treasure: bool,
    has_priced: bool,
    consumed_matters: bool,
    max_net_gain: i64,
    max_color_gain: Pool,
    max_snow_gain: i64,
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
        let has_mode_snow = source.modes.iter().any(|m| m.snow_gain != [0; 6]);
        let can_collapse =
            !source.consumed_matters && !source.snow && !source.treasure && !has_mode_snow;
        if can_collapse {
            if let Some(&idx) = by_class.get(&source.class_id) {
                if buckets[idx].modes == source.modes
                    && !buckets[idx].consumed_matters
                    && !buckets[idx].snow
                    && !buckets[idx].treasure
                {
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
        let max_color_gain = std::array::from_fn(|c| {
            source
                .modes
                .iter()
                .map(|m| m.gain[c].max(0))
                .max()
                .unwrap_or(0)
        });
        let max_snow_gain = source
            .modes
            .iter()
            .map(|m| {
                pool_sum_i128(m.effective_snow_gain(source.snow))
                    .clamp(0, i64::MAX as i128) as i64
            })
            .max()
            .unwrap_or(0);
        let min_life_per_mana = source.modes.iter().map(|m| m.life_loss).min().unwrap_or(0);
        let mut unit_mask = 0u8;
        let is_pure_unit_unpriced = !has_priced
            && source.modes.iter().all(|m| {
                let total = pool_sum_i128(m.gain);
                if total == 1 && m.gain.iter().all(|&amt| amt >= 0) {
                    unit_mask |= pool_color_mask(m.gain);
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
            snow: source.snow,
            treasure: source.treasure,
            has_priced,
            consumed_matters: source.consumed_matters,
            max_net_gain,
            max_color_gain,
            max_snow_gain,
            min_life_per_mana,
            unit_color_mask: unit_mask,
            is_pure_unit_unpriced,
        });
    }
    buckets
}

/// Shared deterministic spend preference for generic costs: `{C}` first,
/// then lowest scarcity, then canonical color index.
#[inline]
fn generic_spend_order(scarcity: [u32; 6]) -> [usize; 6] {
    let mut order = [0usize, 1, 2, 3, 4, 5];
    order.sort_by_key(|&c| (if c == 5 { 0u8 } else { 1u8 }, scarcity[c], c));
    order
}

#[inline]
fn apply_mode_to_pool(pool: Pool, payment: Pool, gain: Pool) -> Option<Pool> {
    checked_add_pools(checked_sub_pools(pool, payment)?, gain)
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
    if generic < 0 || !is_nonnegative_pool(fixed) || !is_nonnegative_pool(pool) {
        return Vec::new();
    }
    let Some(base_rem) = checked_sub_pools(pool, fixed) else {
        return Vec::new();
    };
    if !is_nonnegative_pool(base_rem) {
        return Vec::new();
    }
    if generic == 0 {
        return vec![fixed];
    }
    if pool_sum_i128(base_rem) < i128::from(generic) {
        return Vec::new();
    }
    // Preference order for spending generic input: C (5) first, then lowest scarcity.
    let order = generic_spend_order(scarcity);

    let mut results: Vec<Pool> = Vec::new();
    let mut seen_post: Vec<Pool> = Vec::new();

    // Greedy canonical pick #1: spend surplus above `protect` in preference order.
    let mut payment = fixed;
    let mut need = generic;
    for &c in &order {
        if need == 0 {
            break;
        }
        let surplus = base_rem[c].saturating_sub(protect[c]).max(0);
        let take = surplus.min(need);
        let Some(updated) = payment[c].checked_add(take) else {
            return Vec::new();
        };
        payment[c] = updated;
        need -= take;
    }
    // If still short, dip into protected colors in preference order (allows Signet filtering!).
    for &c in &order {
        if need == 0 {
            break;
        }
        let rem = base_rem[c] - (payment[c] - fixed[c]);
        let take = rem.min(need);
        let Some(updated) = payment[c].checked_add(take) else {
            return Vec::new();
        };
        payment[c] = updated;
        need -= take;
    }
    let mut record_payment = |payment: Pool| {
        if let Some(post) = checked_sub_pools(pool, payment) {
            if !seen_post.contains(&post) {
                seen_post.push(post);
                results.push(payment);
            }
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
                if let Some(sum) = fixed[c].checked_add(generic) {
                    let mut alt = fixed;
                    alt[c] = sum;
                    record_payment(alt);
                }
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
                if let (Some(s1), Some(s2)) = (fixed[c1].checked_add(1), fixed[c2].checked_add(1)) {
                    let mut alt = fixed;
                    alt[c1] = s1;
                    alt[c2] = s2;
                    record_payment(alt);
                }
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
    counts: Vec<u32>,
    pool: Pool,
    snow_pool: Pool,
    life_loss: i64,
    life_paid: i64,
}

struct SolverCtx<'a> {
    buckets: &'a [CollapsedBucket],
    priced_indices: Vec<usize>,
    unpriced_indices: Vec<usize>,
    unique_unpriced_paths: bool,
    primary: SolverDemand,
    required: Pool,
    snow_required: i64,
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
    fn optimistic_reachable(&self, pool: Pool, snow_pool: Pool, counts: &[u32]) -> bool {
        let total_pool = pool_sum_i128(pool);
        let mut deficit = [0i64; 6];
        let mut total_deficit = 0i128;
        for i in 0..6 {
            if pool[i] < self.required[i] {
                deficit[i] = self.required[i] - pool[i];
                total_deficit += i128::from(deficit[i]);
            }
        }
        let need_total = pool_sum_i128(self.primary.fixed)
            + pool_sum_i128(self.primary.reserve)
            + i128::from(self.primary.generic)
            + i128::from(self.snow_required);
        // With fixed colors already covered, no flow instance is needed.
        if total_deficit == 0 && self.snow_required == 0 {
            let mut capacity = total_pool;
            for (bucket, &count) in self.buckets.iter().zip(counts) {
                capacity += i128::from(count) * i128::from(bucket.max_net_gain);
                if capacity >= need_total {
                    return true;
                }
            }
            return capacity >= need_total;
        }
        let mut max_extra_total = 0i128;
        let mut max_extra_snow = 0i128;
        let mut max_color_gain = [0i128; 6];
        let mut unit_buckets: Vec<(u8, i64)> = Vec::new();
        let mut all_unit_unpriced = true;

        for (bi, bucket) in self.buckets.iter().enumerate() {
            let rem = i128::from(counts[bi]);
            if rem <= 0 {
                continue;
            }
            max_extra_total += rem * i128::from(bucket.max_net_gain);
            max_extra_snow += rem * i128::from(bucket.max_snow_gain);
            if bucket.is_pure_unit_unpriced {
                unit_buckets.push((bucket.unit_color_mask, i64::from(counts[bi])));
            } else {
                all_unit_unpriced = false;
                for c in 0..6 {
                    max_color_gain[c] += rem * i128::from(bucket.max_color_gain[c]);
                }
            }
        }
        if total_pool + max_extra_total < need_total {
            return false;
        }
        if self.snow_required > 0
            && pool_sum_i128(snow_pool) + max_extra_snow < i128::from(self.snow_required)
        {
            return false;
        }
        if total_deficit > 0 && all_unit_unpriced {
            return can_cover_fixed_deficits_flow(deficit, &unit_buckets);
        }
        // Check each color deficit against non-unit max gains + unit flow fallback.
        for c in 0..6 {
            if deficit[c] > 0 {
                let unit_cap: i128 = unit_buckets
                    .iter()
                    .filter(|&&(m, _)| (m & (1 << c)) != 0)
                    .map(|&(_, r)| i128::from(r))
                    .sum();
                if max_color_gain[c] + unit_cap < i128::from(deficit[c]) {
                    return false;
                }
            }
        }
        // Check remaining fixed demand after subtracting non-unit upper bounds.
        if total_deficit > 0 {
            let mut residual = [0i64; 6];
            for c in 0..6 {
                residual[c] = (i128::from(deficit[c]) - max_color_gain[c]).max(0) as i64;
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
        leftover_snow: Pool,
        counts: &[u32],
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
            let rem = usize::try_from(counts[bi]).expect("bucket count fits usize");
            let start = bucket.source_ids.len() - rem;
            for &sid in &bucket.source_ids[start..] {
                remaining_sources.push(SolverSource {
                    id: sid,
                    ref_rank: u32::from(sid),
                    class_id: bucket.class_id,
                    snow: bucket.snow,
                    treasure: bucket.treasure,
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
                    leftover_snow,
                    &remaining_sources,
                    opt,
                    0,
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

    fn leftover_after_primary(&self, pool: Pool, snow_pool: Pool) -> (Pool, Pool) {
        let mut rem = pool;
        let mut rem_snow = snow_pool;
        for i in 0..6 {
            rem[i] = rem[i].saturating_sub(self.primary.fixed[i]);
            rem_snow[i] = rem_snow[i].min(rem[i]);
        }
        let order = generic_spend_order(self.scarcity);
        // Pay snow pips first from snow-eligible surplus above reserve.
        let mut snow_need = self.snow_required;
        for &c in &order {
            if snow_need == 0 {
                break;
            }
            let avail = rem[c].saturating_sub(self.primary.reserve[c]).min(rem_snow[c]);
            let take = avail.min(snow_need);
            rem[c] -= take;
            rem_snow[c] -= take;
            snow_need -= take;
        }
        let mut need = self.primary.generic;
        // Preserve scarce colors (and snow provenance when possible) for follow-ups.
        for &c in &order {
            if need == 0 {
                break;
            }
            let avail = rem[c].saturating_sub(self.primary.reserve[c]);
            let take = avail.min(need);
            rem[c] -= take;
            rem_snow[c] = rem_snow[c].min(rem[c]);
            need -= take;
        }
        (rem, rem_snow)
    }

    fn consider_solution(
        &mut self,
        pool: Pool,
        snow_pool: Pool,
        counts: &[u32],
        steps: &[SolverStep],
        mut score: PlanScore,
        life_paid: i64,
    ) {
        let (leftover, leftover_snow) = self.leftover_after_primary(pool, snow_pool);
        let (missed, fu_life) =
            self.evaluate_followup_cost(leftover, leftover_snow, counts, life_paid, score.life_loss);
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
        use std::collections::hash_map::Entry;
        let can_insert = self.visited.len() < MAX_VISITED;
        match self.visited.entry(key) {
            Entry::Occupied(mut entry) => {
                if *entry.get() <= score {
                    return false;
                }
                entry.insert(score);
            }
            Entry::Vacant(entry) if can_insert => {
                entry.insert(score);
            }
            Entry::Vacant(_) => {}
        }
        true
    }

    #[inline]
    fn key_snow(&self, snow_pool: Pool) -> Pool {
        if self.snow_required > 0 {
            snow_pool
        } else {
            [0; 6]
        }
    }

    /// Phase A: explore priced/consuming activations in canonical order, then
    /// transition to Phase B (unpriced remaining sources).
    #[allow(clippy::too_many_arguments)]
    fn visit_phase_a(
        &mut self,
        start_pos: usize,
        pool: Pool,
        snow_pool: Pool,
        counts: &mut [u32],
        steps: &mut Vec<SolverStep>,
        score: PlanScore,
        life_paid: i64,
    ) {
        self.visits = self.visits.saturating_add(1);
        if self.visits > self.visit_limit {
            self.budget_exceeded = true;
            return;
        }
        if self.should_prune(score) {
            return;
        }
        if self
            .primary
            .satisfied_by_with_snow(pool, snow_pool, self.snow_required)
        {
            self.consider_solution(pool, snow_pool, counts, steps, score, life_paid);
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
        if !self.optimistic_reachable(pool, snow_pool, counts) {
            return;
        }
        let key = VisitKey {
            phase: 0,
            bucket_idx: start_pos,
            min_feeder: 0,
            counts: counts.to_vec(),
            pool,
            snow_pool: self.key_snow(snow_pool),
            life_loss: score.life_loss,
            life_paid,
        };
        if !self.record_visit(key, score) {
            return;
        }

        // First try going straight to Phase B (no more priced activations).
        self.visit_phase_b(0, pool, snow_pool, counts, steps, score, life_paid);
        if self.budget_exceeded {
            return;
        }

        // Then try activating an available priced source from `start_pos` onward.
        // Because priced sources like Signet depend on mana ALREADY in pool,
        // if we currently can't pay a priced source we can also tap an unpriced
        // feeder first!
        let mut any_priced_unpayable = false;
        for pos in start_pos..self.priced_indices.len() {
            let bi = self.priced_indices[pos];
            if counts[bi] == 0 {
                continue;
            }
            let bucket = &self.buckets[bi];
            let sid = bucket.source_ids[bucket.source_ids.len()
                - usize::try_from(counts[bi]).expect("bucket count fits usize")];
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
                let snow_gain = mode.effective_snow_gain(bucket.snow);
                for payment in payments {
                    let Some(next_pool) = apply_mode_to_pool(pool, payment, mode.gain) else {
                        continue;
                    };
                    let next_snow: Pool = std::array::from_fn(|c| {
                        snow_pool[c]
                            .min(pool[c].saturating_sub(payment[c]))
                            .saturating_add(snow_gain[c])
                    });
                    counts[bi] -= 1;
                    steps.push(SolverStep {
                        source_id: sid,
                        mode_index: mi,
                        payment,
                    });
                    self.visit_phase_a(
                        pos,
                        next_pool,
                        next_snow,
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
                    let c_bonus: i64 = if mode.gain[5] > 0 { 10 } else { 0 };
                    feeders.push((
                        f_pos,
                        bi,
                        mi,
                        c_bonus.saturating_add(mode.net_total_gain()),
                        mode.life_loss.saturating_neg(),
                    ));
                }
            }
            feeders.sort_by(|a, b| {
                (b.3, b.4)
                    .cmp(&(a.3, a.4))
                    .then_with(|| (a.0, a.1, a.2).cmp(&(b.0, b.1, b.2)))
            });
            for (f_pos, bi, mi, _, _) in feeders {
                let bucket = &self.buckets[bi];
                let mode = &bucket.modes[mi];
                let Some((next_score, next_life_paid)) =
                    self.advance_score(pool, score, life_paid, mode)
                else {
                    continue;
                };
                let sid = bucket.source_ids[bucket.source_ids.len()
                - usize::try_from(counts[bi]).expect("bucket count fits usize")];
                let Some(next_pool) = checked_add_pools(pool, mode.gain) else {
                    continue;
                };
                let Some(next_snow) =
                    checked_add_pools(snow_pool, mode.effective_snow_gain(bucket.snow))
                else {
                    continue;
                };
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
                    next_snow,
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
        snow_pool: Pool,
        counts: &mut [u32],
        steps: &mut Vec<SolverStep>,
        score: PlanScore,
        life_paid: i64,
    ) {
        self.visits = self.visits.saturating_add(1);
        if self.visits > self.visit_limit {
            self.budget_exceeded = true;
            return;
        }
        if self.should_prune(score) {
            return;
        }
        if !self.optimistic_reachable(pool, snow_pool, counts) {
            return;
        }
        let key = VisitKey {
            phase: 1,
            bucket_idx: start_pos,
            min_feeder,
            counts: counts.to_vec(),
            pool,
            snow_pool: self.key_snow(snow_pool),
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
            let sid = bucket.source_ids[bucket.source_ids.len()
                - usize::try_from(counts[bi]).expect("bucket count fits usize")];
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
                let snow_gain = mode.effective_snow_gain(bucket.snow);
                for payment in payments {
                    let Some(next_pool) = apply_mode_to_pool(pool, payment, mode.gain) else {
                        continue;
                    };
                    let next_snow: Pool = std::array::from_fn(|c| {
                        snow_pool[c]
                            .min(pool[c].saturating_sub(payment[c]))
                            .saturating_add(snow_gain[c])
                    });
                    counts[bi] -= 1;
                    steps.push(SolverStep {
                        source_id: sid,
                        mode_index: mi,
                        payment,
                    });
                    self.visit_phase_a(
                        pos,
                        next_pool,
                        next_snow,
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
        // Multi-feeder retry: if a priced activation still cannot be paid (e.g., `{2}`
        // from empty pool needs two unpriced feeders), tap another feeder at or after
        // `min_feeder` (canonical nondecreasing order prevents duplicate permutations).
        if any_priced_unpayable
            && !self
                .primary
                .satisfied_by_with_snow(pool, snow_pool, self.snow_required)
        {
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
                    let sid = bucket.source_ids[bucket.source_ids.len()
                - usize::try_from(counts[bi]).expect("bucket count fits usize")];
                    let Some(next_pool) = checked_add_pools(pool, mode.gain) else {
                        continue;
                    };
                    let Some(next_snow) =
                        checked_add_pools(snow_pool, mode.effective_snow_gain(bucket.snow))
                    else {
                        continue;
                    };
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
                        next_snow,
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
                consumed_sources: score
                    .consumed_sources
                    .saturating_add(u16::from(mode.consumed)),
                activations: score.activations.saturating_add(1),
                conditional_uses: score
                    .conditional_uses
                    .saturating_add(u16::from(mode.conditional)),
                color_waste: score.color_waste.saturating_add(waste),
                flexibility_spent: score.flexibility_spent.saturating_add(flex),
            },
            next_life_paid,
        ))
    }

    /// Phase B: unpriced sources only, using symmetry collapsing (`0..=counts[bi]`)
    /// and flow feasibility pruning.
    #[allow(clippy::too_many_arguments)]
    fn visit_phase_b(
        &mut self,
        u_pos: usize,
        pool: Pool,
        snow_pool: Pool,
        counts: &mut [u32],
        steps: &mut Vec<SolverStep>,
        score: PlanScore,
        life_paid: i64,
    ) {
        self.visits = self.visits.saturating_add(1);
        if self.visits > self.visit_limit {
            self.budget_exceeded = true;
            return;
        }
        if self.should_prune(score) {
            return;
        }
        if self
            .primary
            .satisfied_by_with_snow(pool, snow_pool, self.snow_required)
        {
            self.consider_solution(pool, snow_pool, counts, steps, score, life_paid);
            return;
        }
        if u_pos >= self.unpriced_indices.len() {
            return;
        }
        if !self.optimistic_reachable(pool, snow_pool, counts) {
            return;
        }
        // With no feeder phase and one mode in every bucket, the usage
        // count of each bucket uniquely determines the prefix at u_pos.
        // No two paths can reach the same key. Avoid allocating and hashing
        // it, without changing traversal order, visit counts or caps.
        if !self.unique_unpriced_paths {
            let key = VisitKey {
                phase: 2,
                bucket_idx: u_pos,
                min_feeder: 0,
                counts: counts.to_vec(),
                pool,
                snow_pool: self.key_snow(snow_pool),
                life_loss: score.life_loss,
                life_paid,
            };
            if !self.record_visit(key, score) {
                return;
            }
        }

        let bi = self.unpriced_indices[u_pos];
        let avail = counts[bi];
        if avail == 0 {
            self.visit_phase_b(u_pos + 1, pool, snow_pool, counts, steps, score, life_paid);
            return;
        }

        let bucket = &self.buckets[bi];
        // A singleton is already ordered. Avoid allocating a one-element
        // vector for each search node in an ordinary land payment.
        let mut ordered = Vec::new();
        if bucket.modes.len() > 1 {
            let needed_now = self.remaining_fixed_deficit(pool);
            ordered.extend(
                bucket
                    .modes
                    .iter()
                    .enumerate()
                    .filter(|(_, m)| m.price.is_none())
                    .map(|(mi, m)| {
                        let covers = (0..6).any(|c| m.gain[c] > 0 && needed_now[c] > 0);
                        let (w, f) = color_waste_and_flex(m, needed_now, self.scarcity);
                        (m.life_loss, !covers, f, w, mi)
                    }),
            );
            ordered.sort_unstable();
        }
        let singleton = (bucket.modes.len() == 1 && bucket.modes[0].price.is_none()).then_some(0);
        for mi in singleton
            .into_iter()
            .chain(ordered.into_iter().map(|v| v.4))
        {
            let mode = &bucket.modes[mi];
            let Some((next_score, next_life_paid)) =
                self.advance_score(pool, score, life_paid, mode)
            else {
                continue;
            };
            let sid = bucket.source_ids
                [bucket.source_ids.len() - usize::try_from(avail).expect("bucket count fits usize")];
            let Some(next_pool) = checked_add_pools(pool, mode.gain) else {
                continue;
            };
            let Some(next_snow) =
                checked_add_pools(snow_pool, mode.effective_snow_gain(bucket.snow))
            else {
                continue;
            };
            counts[bi] -= 1;
            steps.push(SolverStep {
                source_id: sid,
                mode_index: mi,
                payment: [0; 6],
            });
            // Stay on same bucket if more identical sources remain (symmetry collapse:
            // advancing only when we stop picking from this bucket avoids permutations).
            self.visit_phase_b(
                u_pos,
                next_pool,
                next_snow,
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
        // Skip remaining sources in this bucket.
        self.visit_phase_b(u_pos + 1, pool, snow_pool, counts, steps, score, life_paid);
    }
}

fn bucket_counts(buckets: &[CollapsedBucket]) -> Result<Vec<u32>, SolverStatus> {
    buckets
        .iter()
        .map(|b| u32::try_from(b.source_ids.len()).map_err(|_| SolverStatus::BudgetExceeded))
        .collect()
}

#[allow(clippy::too_many_arguments)]
fn solve_inner_report(
    pool: Pool,
    initial_snow: Pool,
    sources: &[SolverSource],
    primary: SolverDemand,
    snow_required: i64,
    followups: &[FollowupDemand],
    scarcity: [u32; 6],
    life_budget: Option<i64>,
    max_life_loss: Option<i64>,
    visit_limit: usize,
    evaluate_followups: bool,
) -> SolverReport {
    if !is_nonnegative_pool(pool)
        || !is_nonnegative_pool(initial_snow)
        || !is_nonnegative_pool(primary.fixed)
        || !is_nonnegative_pool(primary.reserve)
        || primary.generic < 0
        || snow_required < 0
    {
        return SolverReport {
            status: SolverStatus::Unpayable,
            solution: None,
            visits: 0,
            budget_exceeded: false,
        };
    }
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
        (
            min_life,
            min_flex,
            std::cmp::Reverse(max_gain),
            b.class_id,
            b.source_ids.first().copied(),
        )
    });

    let mut counts = match bucket_counts(&buckets) {
        Ok(counts) => counts,
        Err(status) => {
            return SolverReport {
                status,
                solution: None,
                visits: 0,
                budget_exceeded: true,
            };
        }
    };
    let mut ctx = SolverCtx {
        unique_unpriced_paths: priced_indices.is_empty()
            && buckets.iter().all(|bucket| bucket.modes.len() == 1),
        buckets: &buckets,
        priced_indices,
        unpriced_indices,
        primary,
        required,
        snow_required,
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
        ctx.visit_phase_b(
            0,
            pool,
            initial_snow,
            &mut counts,
            &mut steps,
            PlanScore::ZERO,
            0,
        );
    } else {
        ctx.visit_phase_a(
            0,
            pool,
            initial_snow,
            &mut counts,
            &mut steps,
            PlanScore::ZERO,
            0,
        );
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

/// Expands hybrid, 2-brid, Phyrexian, hybrid-Phyrexian, snow, and colorless pips
/// into deduplicated `(fixed, generic, snow) -> min_phyrexian_life` branches.
fn expand_mana_pips(
    base_fixed: Pool,
    base_generic: i64,
    base_snow: i64,
    pips: &[ManaPip],
) -> Result<Vec<(Pool, i64, i64, i64)>, SolverStatus> {
    if !is_nonnegative_pool(base_fixed) || base_generic < 0 || base_snow < 0 {
        return Err(SolverStatus::Unpayable);
    }
    let mut states: BTreeMap<(Pool, i64, i64), i64> = BTreeMap::new();
    states.insert((base_fixed, base_generic, base_snow), 0);

    let record = |map: &mut BTreeMap<(Pool, i64, i64), i64>,
                  key: (Pool, i64, i64),
                  life: i64|
     -> Result<(), SolverStatus> {
        let entry = map.entry(key).or_insert(life);
        if life < *entry {
            *entry = life;
        }
        if map.len() > MAX_COST_BRANCHES {
            return Err(SolverStatus::BudgetExceeded);
        }
        Ok(())
    };

    for &pip in pips {
        if !pip.validate() {
            return Err(SolverStatus::Unpayable);
        }
        let mut next: BTreeMap<(Pool, i64, i64), i64> = BTreeMap::new();
        for (&(fixed, generic, snow), &life) in &states {
            let add_color = |c: u8| -> Result<Pool, SolverStatus> {
                let mut f = fixed;
                let idx = usize::from(c);
                f[idx] = f[idx].checked_add(1).ok_or(SolverStatus::Unpayable)?;
                Ok(f)
            };
            match pip {
                ManaPip::Color(c) => {
                    record(&mut next, (add_color(c)?, generic, snow), life)?;
                }
                ManaPip::Colorless => {
                    record(&mut next, (add_color(5)?, generic, snow), life)?;
                }
                ManaPip::Snow => {
                    let s = snow.checked_add(1).ok_or(SolverStatus::Unpayable)?;
                    record(&mut next, (fixed, generic, s), life)?;
                }
                ManaPip::Hybrid(a, b) => {
                    record(&mut next, (add_color(a)?, generic, snow), life)?;
                    record(&mut next, (add_color(b)?, generic, snow), life)?;
                }
                ManaPip::Twobrid(c) => {
                    record(&mut next, (add_color(c)?, generic, snow), life)?;
                    let g = generic.checked_add(2).ok_or(SolverStatus::Unpayable)?;
                    record(&mut next, (fixed, g, snow), life)?;
                }
                ManaPip::Phyrexian(c) => {
                    record(&mut next, (add_color(c)?, generic, snow), life)?;
                    let l = life.checked_add(2).ok_or(SolverStatus::Unpayable)?;
                    record(&mut next, (fixed, generic, snow), l)?;
                }
                ManaPip::HybridPhyrexian(a, b) => {
                    record(&mut next, (add_color(a)?, generic, snow), life)?;
                    record(&mut next, (add_color(b)?, generic, snow), life)?;
                    let l = life.checked_add(2).ok_or(SolverStatus::Unpayable)?;
                    record(&mut next, (fixed, generic, snow), l)?;
                }
            }
        }
        states = next;
    }

    let mut branches: Vec<(Pool, i64, i64, i64)> = states
        .into_iter()
        .map(|((fixed, generic, snow), life)| (fixed, generic, snow, life))
        .collect();
    branches.sort_by_key(|&(fixed, generic, snow, life)| {
        (life, pool_sum_i128(fixed), generic, snow, fixed)
    });
    Ok(branches)
}

/// Enumerates canonical residual `(fixed, generic)` states reachable with
/// Convoke (CR 702.51), Delve (CR 702.66), and Improvise (CR 702.126).
/// Never reduces `{C}` (`fixed[5]`) or `{S}` (`snow`).
fn expand_cost_assists(
    base_fixed: Pool,
    base_generic: i64,
    assists: &[CostAssistSource],
    allow_convoke: bool,
    allow_delve: bool,
    allow_improvise: bool,
) -> (Vec<((Pool, i64), (u32, Vec<CostAssistStep>))>, bool) {
    let mut eligible: Vec<&CostAssistSource> = assists
        .iter()
        .filter(|a| match a.kind {
            CostAssistKind::Convoke => allow_convoke,
            CostAssistKind::Delve => allow_delve,
            CostAssistKind::Improvise => allow_improvise,
        })
        .collect();
    eligible.sort_by_key(|a| (a.penalty, a.kind, a.id));

    let mut frontier: BTreeMap<(Pool, i64), (u32, Vec<CostAssistStep>)> = BTreeMap::new();
    frontier.insert((base_fixed, base_generic), (0, Vec::new()));
    let mut truncated = false;

    for assist in eligible {
        if frontier
            .keys()
            .all(|&(f, g)| g == 0 && (0..5).all(|c| f[c] == 0))
        {
            break;
        }
        let mut next = frontier.clone();
        let mut try_insert = |key: (Pool, i64), penalty: u32, steps: Vec<CostAssistStep>| {
            let better = match next.get(&key) {
                None => true,
                Some((old_pen, old_steps)) => {
                    (penalty, steps.len(), &steps) < (*old_pen, old_steps.len(), old_steps)
                }
            };
            if better {
                next.insert(key, (penalty, steps));
            }
            if next.len() > MAX_ASSIST_BRANCHES {
                truncated = true;
                false
            } else {
                true
            }
        };
        'outer: for (&(fixed, generic), (pen, steps)) in &frontier {
            let new_pen = pen.saturating_add(assist.penalty);
            if generic > 0 {
                let mut new_steps = steps.clone();
                new_steps.push(CostAssistStep {
                    source_id: assist.id,
                    kind: assist.kind,
                    paid_color: None,
                });
                if !try_insert((fixed, generic - 1), new_pen, new_steps) {
                    break 'outer;
                }
            }
            if assist.kind == CostAssistKind::Convoke {
                for c in 0..5u8 {
                    let ci = usize::from(c);
                    if (assist.color_mask & (1 << c)) != 0 && fixed[ci] > 0 {
                        let mut new_fixed = fixed;
                        new_fixed[ci] -= 1;
                        let mut new_steps = steps.clone();
                        new_steps.push(CostAssistStep {
                            source_id: assist.id,
                            kind: assist.kind,
                            paid_color: Some(c),
                        });
                        if !try_insert((new_fixed, generic), new_pen, new_steps) {
                            break 'outer;
                        }
                    }
                }
            }
        }
        frontier = next;
        if truncated {
            break;
        }
    }
    (frontier.into_iter().collect(), truncated)
}

#[allow(clippy::too_many_arguments)]
pub fn solve_snow_mana_plan_with_visit_limit(
    pool: Pool,
    initial_snow: Pool,
    sources: &[SolverSource],
    primary: SolverDemand,
    snow_required: i64,
    followups: &[FollowupDemand],
    scarcity: [u32; 6],
    life_budget: Option<i64>,
    max_life_loss: Option<i64>,
    visit_limit: usize,
) -> SolverReport {
    solve_inner_report(
        pool,
        initial_snow,
        sources,
        primary,
        snow_required,
        followups,
        scarcity,
        life_budget,
        max_life_loss,
        visit_limit,
        true,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn solve_complex_mana_plan_with_visit_limit(
    pool: Pool,
    initial_snow: Pool,
    sources: &[SolverSource],
    cost: &ComplexManaCost,
    assists: &[CostAssistSource],
    followups: &[FollowupDemand],
    scarcity: [u32; 6],
    life_budget: Option<i64>,
    max_life_loss: Option<i64>,
    visit_limit: usize,
) -> ComplexManaReport {
    if !is_nonnegative_pool(pool)
        || !is_nonnegative_pool(initial_snow)
        || !is_nonnegative_pool(cost.reserve)
    {
        return ComplexManaReport {
            status: SolverStatus::Unpayable,
            solution: None,
            visits: 0,
            branches_explored: 0,
            budget_exceeded: false,
        };
    }
    let branches = match expand_mana_pips(cost.fixed, cost.generic, cost.snow, &cost.pips) {
        Ok(b) => b,
        Err(status) => {
            return ComplexManaReport {
                status,
                solution: None,
                visits: 0,
                branches_explored: 0,
                budget_exceeded: status == SolverStatus::BudgetExceeded,
            };
        }
    };

    let mut remaining_visits = visit_limit;
    let mut total_visits = 0usize;
    let mut branches_explored = 0usize;
    let mut any_truncated = false;
    let mut best: Option<ComplexManaSolution> = None;

    'branches: for (branch_fixed, branch_generic, branch_snow, phyrexian_life) in branches {
        let rem_life_budget = match life_budget {
            Some(b) if b < phyrexian_life => continue,
            Some(b) => Some(b - phyrexian_life),
            None => None,
        };
        let rem_max_life_loss = match max_life_loss {
            Some(b) if b < phyrexian_life => continue,
            Some(b) => Some(b - phyrexian_life),
            None => None,
        };
        if remaining_visits == 0 {
            any_truncated = true;
            break 'branches;
        }
        let (assist_states, assist_truncated) = expand_cost_assists(
            branch_fixed,
            branch_generic,
            assists,
            cost.allow_convoke,
            cost.allow_delve,
            cost.allow_improvise,
        );
        if assist_truncated {
            any_truncated = true;
        }
        for ((res_fixed, res_generic), (assist_penalty, assist_steps)) in assist_states {
            if remaining_visits == 0 {
                any_truncated = true;
                break 'branches;
            }
            let report = solve_inner_report(
                pool,
                initial_snow,
                sources,
                SolverDemand {
                    fixed: res_fixed,
                    generic: res_generic,
                    reserve: cost.reserve,
                },
                branch_snow,
                followups,
                scarcity,
                rem_life_budget,
                rem_max_life_loss,
                remaining_visits,
                true,
            );
            branches_explored = branches_explored.saturating_add(1);
            total_visits = total_visits.saturating_add(report.visits);
            remaining_visits = remaining_visits.saturating_sub(report.visits);
            if report.budget_exceeded {
                any_truncated = true;
            }
            if let Some(mut sol) = report.solution {
                sol.score.life_loss = sol.score.life_loss.saturating_add(phyrexian_life);
                sol.score.total_life_loss = sol.score.total_life_loss.saturating_add(phyrexian_life);
                let is_better = match &best {
                    None => true,
                    Some(prev) => {
                        (
                            sol.score,
                            assist_penalty,
                            assist_steps.len(),
                            &assist_steps,
                        ) < (
                            prev.solver.score,
                            prev.assist_penalty,
                            prev.assists.len(),
                            &prev.assists,
                        )
                    }
                };
                if is_better {
                    best = Some(ComplexManaSolution {
                        solver: sol,
                        assists: assist_steps,
                        phyrexian_life,
                        assist_penalty,
                    });
                }
            }
        }
    }

    let status = match (&best, any_truncated) {
        (Some(_), false) => SolverStatus::Optimal,
        (Some(_), true) => SolverStatus::BoundedIncumbent,
        (None, true) => SolverStatus::BudgetExceeded,
        (None, false) => SolverStatus::Unpayable,
    };
    ComplexManaReport {
        status,
        solution: best,
        visits: total_visits,
        branches_explored,
        budget_exceeded: any_truncated,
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
        [0; 6],
        sources,
        primary,
        0,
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
    fn one_or_two_color_demands_match_all_assignments_of_three_sources() {
        // Each source can supply the first color, the second, both as
        // alternatives, or neither. Enumerate all assignments including idle.
        for first in 0..6 {
            for second in first + 1..6 {
                let a = 1u8 << first;
                let b = 1u8 << second;
                for masks in 0..64 {
                    let sources: [u8; 3] =
                        std::array::from_fn(|i| [0, a, b, a | b][(masks >> (2 * i)) & 3]);
                    let supply = sources.map(|m| (m, 1));
                    for left in 0..=3 {
                        for right in 0..=3 {
                            let mut demand = [0; 6];
                            demand[first] = left;
                            demand[second] = right;
                            let possible = (0..27).any(|mut assignment| {
                                let mut paid = [0i64; 2];
                                for source in sources {
                                    match assignment % 3 {
                                        1 if source & a != 0 => paid[0] += 1,
                                        2 if source & b != 0 => paid[1] += 1,
                                        _ => {}
                                    }
                                    assignment /= 3;
                                }
                                paid[0] >= left && paid[1] >= right
                            });
                            assert_eq!(can_cover_fixed_deficits_flow(demand, &supply), possible);
                        }
                    }
                }
            }
        }
        let mut demand = [0; 6];
        demand[2] = 2;
        demand[5] = 1;
        assert!(!can_cover_fixed_deficits_flow(demand, &[(36, 2)]));
        assert!(can_cover_fixed_deficits_flow(demand, &[(36, 2), (4, 1)]));
        assert!(!can_cover_fixed_deficits_flow(demand, &[(36, -1), (4, 3)]));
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
    fn fixed_source_search_keeps_the_first_witness_and_honors_its_budget() {
        // One colorless source followed by identically colored lands. In
        // this fixture each source has only one mode and no input payment.
        let mut sources = vec![basic_land(0, 0, 5)];
        sources.extend((1..16).map(|id| basic_land(id, 0, 4)));
        let demand = SolverDemand {
            fixed: [0, 0, 0, 0, 2, 0],
            generic: 6,
            reserve: [0; 6],
        };
        let solve = |limit| {
            solve_mana_plan_with_visit_limit(
                [0; 6], &sources, demand, &[], [2, 2, 2, 2, 2, 0], None, None, limit,
            )
        };
        let short = solve(1);
        assert_eq!(short.status, SolverStatus::BudgetExceeded);
        assert!(short.solution.is_none());
        let capped = solve(32);
        assert_eq!(capped.status, SolverStatus::BoundedIncumbent);
        assert!(capped.budget_exceeded);
        let first = capped.solution.as_ref().unwrap();
        assert_eq!(
            first.steps.iter().map(|step| step.source_id).collect::<Vec<_>>(),
            (0..8).collect::<Vec<u16>>()
        );
        assert_eq!(first.final_pool, [0, 0, 0, 0, 7, 1]);
        assert_eq!(capped.into_outcome(), SolverOutcome::BudgetExceeded);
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

    #[test]
    fn mana_pip_parses_hybrid_twobrid_phyrexian_snow_and_colorless() {
        assert_eq!(ManaPip::parse("{W/U}"), Some(ManaPip::Hybrid(0, 1)));
        assert_eq!(ManaPip::parse("{2/W}"), Some(ManaPip::Twobrid(0)));
        assert_eq!(ManaPip::parse("{U/P}"), Some(ManaPip::Phyrexian(1)));
        assert_eq!(
            ManaPip::parse("{W/U/P}"),
            Some(ManaPip::HybridPhyrexian(0, 1))
        );
        assert_eq!(ManaPip::parse("{S}"), Some(ManaPip::Snow));
        assert_eq!(ManaPip::parse("{C}"), Some(ManaPip::Colorless));
        assert_eq!(ManaPip::parse("g"), Some(ManaPip::Color(4)));
        assert_eq!(ManaPip::parse("{W/W}"), None);
        assert_eq!(ManaPip::parse("{C/P}"), None);
        assert_eq!(ManaPip::parse("{2/C}"), None);
    }

    #[test]
    fn complex_solver_handles_hybrid_twobrid_phyrexian_snow_and_colorless() {
        // Hybrid {W/U} paid by a single Island.
        let hybrid_cost = ComplexManaCost {
            pips: vec![ManaPip::Hybrid(0, 1)],
            ..ComplexManaCost::default()
        };
        let hybrid_rep = solve_complex_mana_plan_with_visit_limit(
            [0; 6],
            [0; 6],
            &[basic_land(0, 1, 1)],
            &hybrid_cost,
            &[],
            &[],
            [2; 6],
            None,
            None,
            VISIT_LIMIT,
        );
        assert_eq!(hybrid_rep.status, SolverStatus::Optimal);
        assert_eq!(hybrid_rep.solution.unwrap().phyrexian_life, 0);

        // 2-brid {2/W} with 1 Plains beats 2 generic (fewer activations).
        let twobrid_cost = ComplexManaCost {
            pips: vec![ManaPip::Twobrid(0)],
            ..ComplexManaCost::default()
        };
        let twobrid_rep = solve_complex_mana_plan_with_visit_limit(
            [0; 6],
            [0; 6],
            &[basic_land(0, 1, 0), basic_land(1, 2, 5), basic_land(2, 2, 5)],
            &twobrid_cost,
            &[],
            &[],
            [2; 6],
            None,
            None,
            VISIT_LIMIT,
        );
        assert_eq!(twobrid_rep.status, SolverStatus::Optimal);
        let twobrid_sol = twobrid_rep.solution.unwrap();
        assert_eq!(twobrid_sol.solver.steps.len(), 1);
        assert_eq!(twobrid_sol.solver.steps[0].source_id, 0);

        // Phyrexian {U/P} pays 2 life when no Island exists, fails when life_budget=1.
        let phy_cost = ComplexManaCost {
            pips: vec![ManaPip::Phyrexian(1)],
            ..ComplexManaCost::default()
        };
        let phy_ok = solve_complex_mana_plan_with_visit_limit(
            [0; 6],
            [0; 6],
            &[],
            &phy_cost,
            &[],
            &[],
            [2; 6],
            Some(2),
            None,
            VISIT_LIMIT,
        );
        assert_eq!(phy_ok.status, SolverStatus::Optimal);
        let phy_sol = phy_ok.solution.unwrap();
        assert_eq!(phy_sol.phyrexian_life, 2);
        assert_eq!(phy_sol.solver.score.life_loss, 2);
        assert_eq!(phy_sol.solver.score.total_life_loss, 2);

        let phy_short = solve_complex_mana_plan_with_visit_limit(
            [0; 6],
            [0; 6],
            &[],
            &phy_cost,
            &[],
            &[],
            [2; 6],
            Some(1),
            None,
            VISIT_LIMIT,
        );
        assert_eq!(phy_short.status, SolverStatus::Unpayable);

        // Hybrid Phyrexian {W/U/P} prefers paying {W} (0 life) over 2 life.
        let hphy_cost = ComplexManaCost {
            pips: vec![ManaPip::HybridPhyrexian(0, 1)],
            ..ComplexManaCost::default()
        };
        let hphy_rep = solve_complex_mana_plan_with_visit_limit(
            [0; 6],
            [0; 6],
            &[basic_land(0, 1, 0)],
            &hphy_cost,
            &[],
            &[],
            [2; 6],
            Some(10),
            None,
            VISIT_LIMIT,
        );
        assert_eq!(hphy_rep.status, SolverStatus::Optimal);
        assert_eq!(hphy_rep.solution.unwrap().phyrexian_life, 0);

        // Snow {U}{S} needs a snow mana beyond the fixed {U} requirement.
        let mut snow_island = basic_land(0, 10, 1);
        snow_island.snow = true;
        let regular_island = basic_land(1, 1, 1);
        let snow_cost = ComplexManaCost {
            fixed: [0, 1, 0, 0, 0, 0],
            pips: vec![ManaPip::Snow],
            ..ComplexManaCost::default()
        };
        let snow_ok = solve_complex_mana_plan_with_visit_limit(
            [0; 6],
            [0; 6],
            &[snow_island.clone(), regular_island],
            &snow_cost,
            &[],
            &[],
            [2; 6],
            None,
            None,
            VISIT_LIMIT,
        );
        assert_eq!(snow_ok.status, SolverStatus::Optimal);
        let snow_fail = solve_complex_mana_plan_with_visit_limit(
            [0; 6],
            [0; 6],
            &[snow_island],
            &snow_cost,
            &[],
            &[],
            [2; 6],
            None,
            None,
            VISIT_LIMIT,
        );
        assert_eq!(snow_fail.status, SolverStatus::Unpayable);

        // Explicit {C} cannot be paid by generic colored mana.
        let cl_cost = ComplexManaCost {
            pips: vec![ManaPip::Colorless],
            ..ComplexManaCost::default()
        };
        let cl_fail = solve_complex_mana_plan_with_visit_limit(
            [0; 6],
            [0; 6],
            &[basic_land(0, 1, 0)],
            &cl_cost,
            &[],
            &[],
            [2; 6],
            None,
            None,
            VISIT_LIMIT,
        );
        assert_eq!(cl_fail.status, SolverStatus::Unpayable);
    }

    #[test]
    fn complex_solver_supports_convoke_delve_improvise_and_blocks_c_or_snow() {
        let assists = vec![
            CostAssistSource {
                id: 10,
                kind: CostAssistKind::Convoke,
                color_mask: 1 << 4, // Green creature
                penalty: 1,
            },
            CostAssistSource {
                id: 11,
                kind: CostAssistKind::Delve,
                color_mask: 0,
                penalty: 0,
            },
            CostAssistSource {
                id: 12,
                kind: CostAssistKind::Improvise,
                color_mask: 0,
                penalty: 2,
            },
        ];
        // {2}{G} paid entirely with Convoke(G) + Delve(1) + Improvise(1).
        let cost = ComplexManaCost {
            fixed: [0, 0, 0, 0, 1, 0],
            generic: 2,
            allow_convoke: true,
            allow_delve: true,
            allow_improvise: true,
            ..ComplexManaCost::default()
        };
        let rep = solve_complex_mana_plan_with_visit_limit(
            [0; 6],
            [0; 6],
            &[],
            &cost,
            &assists,
            &[],
            [2; 6],
            None,
            None,
            VISIT_LIMIT,
        );
        assert_eq!(rep.status, SolverStatus::Optimal);
        let sol = rep.solution.unwrap();
        assert_eq!(sol.assists.len(), 3);
        assert!(sol.solver.steps.is_empty());

        // Delve/Improvise/Convoke must NEVER pay {C} or {S}.
        let c_s_cost = ComplexManaCost {
            pips: vec![ManaPip::Colorless, ManaPip::Snow],
            allow_convoke: true,
            allow_delve: true,
            allow_improvise: true,
            ..ComplexManaCost::default()
        };
        let blocked = solve_complex_mana_plan_with_visit_limit(
            [0; 6],
            [0; 6],
            &[],
            &c_s_cost,
            &assists,
            &[],
            [2; 6],
            None,
            None,
            VISIT_LIMIT,
        );
        assert_eq!(blocked.status, SolverStatus::Unpayable);
    }

    #[test]
    fn complex_solver_preserves_bounded_incumbent_when_later_branch_truncates() {
        // Branch 1 ({W}) succeeds quickly; Branch 2 ({U}) cannot finish inside a tiny cap.
        let cost = ComplexManaCost {
            pips: vec![ManaPip::Hybrid(0, 1)],
            ..ComplexManaCost::default()
        };
        let rep = solve_complex_mana_plan_with_visit_limit(
            [0; 6],
            [0; 6],
            &[painland(0, 1, 0, 1), basic_land(1, 2, 0)],
            &cost,
            &[],
            &[],
            [2; 6],
            None,
            None,
            4,
        );
        assert_eq!(rep.status, SolverStatus::BoundedIncumbent);
        assert!(rep.budget_exceeded);
        assert!(rep.has_incumbent());
        assert!(!rep.is_optimal());
    }

    #[test]
    fn bucket_counts_widen_beyond_u16_max_without_truncation() {
        const TOTAL: usize = 70_000;
        let mut sources = Vec::with_capacity(TOTAL);
        sources.push(SolverSource {
            id: 42,
            ref_rank: 0,
            class_id: 0,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes: vec![SolverMode {
                gain: [0, 0, 0, 0, 1, 0],
                snow_gain: [0; 6],
                price: None,
                life_loss: 0,
                life_payment_only: 0,
                consumed: false,
                conditional: false,
                flexibility_cost: 2,
            }],
        });
        for _ in 1..TOTAL {
            let mut s = sources[0].clone();
            s.id = 1;
            s.ref_rank = 1;
            sources.push(s);
        }
        let buckets = build_buckets(&sources);
        assert_eq!(buckets.len(), 1);
        let counts = bucket_counts(&buckets).expect("70_000 fits in u32");
        assert_eq!(counts, vec![70_000u32]);

        let demand_exact = SolverDemand {
            fixed: [0; 6],
            generic: 70_000,
            reserve: [0; 6],
        };
        let demand_over = SolverDemand {
            fixed: [0; 6],
            generic: 70_001,
            reserve: [0; 6],
        };
        let ctx_exact = SolverCtx {
            buckets: &buckets,
            priced_indices: Vec::new(),
            unpriced_indices: vec![0],
            unique_unpriced_paths: true,
            primary: demand_exact,
            required: [0; 6],
            snow_required: 0,
            followups: &[],
            scarcity: [2; 6],
            life_budget: None,
            max_life_loss: None,
            visit_limit: VISIT_LIMIT,
            visits: 0,
            budget_exceeded: false,
            followup_budget_exceeded: Cell::new(false),
            visited: HashMap::new(),
            best: None,
            evaluate_followups: false,
        };
        assert!(ctx_exact.optimistic_reachable([0; 6], [0; 6], &counts));
        let ctx_over = SolverCtx {
            primary: demand_over,
            ..ctx_exact
        };
        assert!(!ctx_over.optimistic_reachable([0; 6], [0; 6], &counts));

        // Solving for {1} must index `source_ids[70_000 - 70_000] == 42`,
        // not the truncated `source_ids[70_000 - 65_535] == 1`.
        let rep = solve_inner_report(
            [0; 6],
            [0; 6],
            &sources,
            SolverDemand {
                fixed: [0; 6],
                generic: 1,
                reserve: [0; 6],
            },
            0,
            &[],
            [2; 6],
            None,
            None,
            VISIT_LIMIT,
            false,
        );
        assert_eq!(rep.status, SolverStatus::Optimal);
        let sol = rep.solution.expect("expected optimal solution");
        assert_eq!(sol.steps.len(), 1);
        assert_eq!(sol.steps[0].source_id, 42);
    }
}
