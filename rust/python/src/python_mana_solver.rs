//! PyO3 bridge for the unified lex-scored mana solver (`MANA_SOLVER_ABI = 1`).

use std::collections::HashMap;
use std::sync::Mutex;

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyTuple};

use _np_rules_native::mana_search::Pool;
use _np_rules_native::mana_solver::{
    self, ComplexManaCost, ComplexManaReport, CostAssistKind, CostAssistSource, FollowupDemand,
    ManaPip, PlanScore, SolverDemand, SolverMode, SolverReport, SolverSolution, SolverSource,
    SolverStatus,
};

fn extract_pool(value: &Bound<'_, PyAny>) -> PyResult<Pool> {
    let seq = value.cast::<PyTuple>()?;
    if seq.len() != 6 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Mana pool tuple must have length 6 (W,U,B,R,G,C)",
        ));
    }
    let mut pool = [0i64; 6];
    for (i, item) in seq.iter().enumerate() {
        pool[i] = item.extract::<i64>()?;
    }
    Ok(pool)
}

fn extract_scarcity(value: &Bound<'_, PyAny>) -> PyResult<[u32; 6]> {
    let seq = value.cast::<PyTuple>()?;
    if seq.len() != 6 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Color scarcity tuple must have length 6",
        ));
    }
    let mut out = [0u32; 6];
    for (i, item) in seq.iter().enumerate() {
        out[i] = item.extract::<u32>()?;
    }
    Ok(out)
}

fn extract_demand(dict: &Bound<'_, PyDict>) -> PyResult<SolverDemand> {
    let fixed = match dict.get_item("fixed")? {
        Some(v) => extract_pool(&v)?,
        None => [0; 6],
    };
    let generic = match dict.get_item("generic")? {
        Some(v) => v.extract::<i64>()?,
        None => 0,
    };
    let reserve = match dict.get_item("reserve")? {
        Some(v) => extract_pool(&v)?,
        None => [0; 6],
    };
    Ok(SolverDemand {
        fixed,
        generic,
        reserve,
    })
}

fn extract_sources(items: &Bound<'_, PyList>) -> PyResult<Vec<SolverSource>> {
    let mut sources = Vec::with_capacity(items.len());
    for entry in items.iter() {
        let d = entry.cast::<PyDict>()?;
        let id = d
            .get_item("id")?
            .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("source missing id"))?
            .extract::<u16>()?;
        let ref_rank = match d.get_item("ref_rank")? {
            Some(v) => v.extract::<u32>()?,
            None => u32::from(id),
        };
        let class_id = match d.get_item("class_id")? {
            Some(v) => v.extract::<u16>()?,
            None => id,
        };
        let snow = d
            .get_item("snow")?
            .map(|v| v.extract::<bool>())
            .transpose()?
            .unwrap_or(false);
        let treasure = d
            .get_item("treasure")?
            .map(|v| v.extract::<bool>())
            .transpose()?
            .unwrap_or(false);
        let consumed_matters = d
            .get_item("consumed_matters")?
            .map(|v| v.extract::<bool>())
            .transpose()?
            .unwrap_or(false);
        let modes_obj = d
            .get_item("modes")?
            .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("source missing modes"))?;
        let modes_list = modes_obj.cast::<PyList>()?;
        let mut modes = Vec::with_capacity(modes_list.len());
        for m_entry in modes_list.iter() {
            let md = m_entry.cast::<PyDict>()?;
            let gain =
                extract_pool(&md.get_item("gain")?.ok_or_else(|| {
                    pyo3::exceptions::PyValueError::new_err("mode missing gain")
                })?)?;
            let snow_gain = match md.get_item("snow_gain")? {
                Some(v) if !v.is_none() => extract_pool(&v)?,
                _ => [0; 6],
            };
            let price = match md.get_item("price")? {
                Some(v) if !v.is_none() => {
                    let pt = v.cast::<PyTuple>()?;
                    if pt.len() != 2 {
                        return Err(pyo3::exceptions::PyValueError::new_err(
                            "mode price must be (fixed_tuple, generic_int)",
                        ));
                    }
                    Some((
                        extract_pool(&pt.get_item(0)?)?,
                        pt.get_item(1)?.extract::<i64>()?,
                    ))
                }
                _ => None,
            };
            let life_loss = md
                .get_item("life_loss")?
                .map(|v| v.extract::<i64>())
                .transpose()?
                .unwrap_or(0);
            let life_payment_only = md
                .get_item("life_payment_only")?
                .map(|v| v.extract::<i64>())
                .transpose()?
                .unwrap_or(0);
            let consumed = md
                .get_item("consumed")?
                .map(|v| v.extract::<bool>())
                .transpose()?
                .unwrap_or(false);
            let conditional = md
                .get_item("conditional")?
                .map(|v| v.extract::<bool>())
                .transpose()?
                .unwrap_or(false);
            let flexibility_cost = md
                .get_item("flexibility_cost")?
                .map(|v| v.extract::<u32>())
                .transpose()?
                .unwrap_or_else(|| SolverMode::default_flexibility_cost(gain, 1));
            modes.push(SolverMode {
                gain,
                snow_gain,
                price,
                life_loss,
                life_payment_only,
                consumed,
                conditional,
                flexibility_cost,
            });
        }
        sources.push(SolverSource {
            id,
            ref_rank,
            class_id,
            snow,
            treasure,
            consumed_matters,
            modes,
        });
    }
    Ok(sources)
}

fn extract_followups(items: Option<&Bound<'_, PyList>>) -> PyResult<Vec<FollowupDemand>> {
    let Some(list) = items else {
        return Ok(Vec::new());
    };
    let mut out = Vec::with_capacity(list.len());
    for entry in list.iter() {
        let fd = entry.cast::<PyDict>()?;
        let weight = fd
            .get_item("weight")?
            .map(|v| v.extract::<u16>())
            .transpose()?
            .unwrap_or(10);
        let opts_obj = fd
            .get_item("options")?
            .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("followup missing options"))?;
        let opts_list = opts_obj.cast::<PyList>()?;
        let mut options = Vec::with_capacity(opts_list.len());
        for o in opts_list.iter() {
            options.push(extract_demand(o.cast::<PyDict>()?)?);
        }
        out.push(FollowupDemand { weight, options });
    }
    Ok(out)
}

fn extract_pip(value: &Bound<'_, PyAny>) -> PyResult<ManaPip> {
    let text = value.extract::<String>()?;
    ManaPip::parse(&text).ok_or_else(|| {
        pyo3::exceptions::PyValueError::new_err(format!("invalid mana pip: {text:?}"))
    })
}

fn extract_complex_cost(dict: &Bound<'_, PyDict>) -> PyResult<ComplexManaCost> {
    let fixed = match dict.get_item("fixed")? {
        Some(v) => extract_pool(&v)?,
        None => [0; 6],
    };
    let generic = match dict.get_item("generic")? {
        Some(v) => v.extract::<i64>()?,
        None => 0,
    };
    let snow = match dict.get_item("snow")? {
        Some(v) => v.extract::<i64>()?,
        None => 0,
    };
    let reserve = match dict.get_item("reserve")? {
        Some(v) => extract_pool(&v)?,
        None => [0; 6],
    };
    let pips = match dict.get_item("pips")? {
        Some(v) if !v.is_none() => {
            let list = v.cast::<PyList>()?;
            let mut out = Vec::with_capacity(list.len());
            for item in list.iter() {
                out.push(extract_pip(&item)?);
            }
            out
        }
        _ => Vec::new(),
    };
    let allow_convoke = dict
        .get_item("allow_convoke")?
        .map(|v| v.extract::<bool>())
        .transpose()?
        .unwrap_or(false);
    let allow_delve = dict
        .get_item("allow_delve")?
        .map(|v| v.extract::<bool>())
        .transpose()?
        .unwrap_or(false);
    let allow_improvise = dict
        .get_item("allow_improvise")?
        .map(|v| v.extract::<bool>())
        .transpose()?
        .unwrap_or(false);
    Ok(ComplexManaCost {
        fixed,
        generic,
        snow,
        reserve,
        pips,
        allow_convoke,
        allow_delve,
        allow_improvise,
    })
}

fn extract_assists(items: Option<&Bound<'_, PyList>>) -> PyResult<Vec<CostAssistSource>> {
    let Some(list) = items else {
        return Ok(Vec::new());
    };
    let mut out = Vec::with_capacity(list.len());
    for entry in list.iter() {
        let d = entry.cast::<PyDict>()?;
        let id = d
            .get_item("id")?
            .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("assist missing id"))?
            .extract::<u16>()?;
        let kind_str = d
            .get_item("kind")?
            .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("assist missing kind"))?
            .extract::<String>()?;
        let kind = match kind_str.as_str() {
            "convoke" => CostAssistKind::Convoke,
            "delve" => CostAssistKind::Delve,
            "improvise" => CostAssistKind::Improvise,
            other => {
                return Err(pyo3::exceptions::PyValueError::new_err(format!(
                    "unknown cost assist kind: {other:?}"
                )));
            }
        };
        let color_mask = d
            .get_item("color_mask")?
            .map(|v| v.extract::<u8>())
            .transpose()?
            .unwrap_or(0);
        if (color_mask & !0b0001_1111) != 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "assist color_mask must only set WUBRG bits 0..=4",
            ));
        }
        let penalty = d
            .get_item("penalty")?
            .map(|v| v.extract::<u32>())
            .transpose()?
            .unwrap_or(0);
        out.push(CostAssistSource {
            id,
            kind,
            color_mask,
            penalty,
        });
    }
    Ok(out)
}

fn status_str(status: SolverStatus) -> &'static str {
    match status {
        SolverStatus::Optimal => "optimal",
        SolverStatus::BoundedIncumbent => "bounded_incumbent",
        SolverStatus::Unpayable => "unpayable",
        SolverStatus::BudgetExceeded => "budget_exceeded",
    }
}

fn assist_kind_str(kind: CostAssistKind) -> &'static str {
    match kind {
        CostAssistKind::Convoke => "convoke",
        CostAssistKind::Delve => "delve",
        CostAssistKind::Improvise => "improvise",
    }
}

fn score_to_dict<'py>(py: Python<'py>, score: PlanScore) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    d.set_item("missed_followup_weight", score.missed_followup_weight)?;
    d.set_item("total_life_loss", score.total_life_loss)?;
    d.set_item("followup_life_loss", score.followup_life_loss)?;
    d.set_item("life_loss", score.life_loss)?;
    d.set_item("consumed_sources", score.consumed_sources)?;
    d.set_item("activations", score.activations)?;
    d.set_item("conditional_uses", score.conditional_uses)?;
    d.set_item("color_waste", score.color_waste)?;
    d.set_item("flexibility_spent", score.flexibility_spent)?;
    Ok(d)
}

fn populate_solution_dict<'py>(
    py: Python<'py>,
    result: &Bound<'py, PyDict>,
    sol: SolverSolution,
) -> PyResult<()> {
    let steps = PyList::empty(py);
    for step in sol.steps {
        let sd = PyDict::new(py);
        sd.set_item("source_id", step.source_id)?;
        sd.set_item("mode_index", step.mode_index)?;
        sd.set_item("payment", step.payment)?;
        steps.append(sd)?;
    }
    result.set_item("steps", steps)?;
    result.set_item("final_pool", sol.final_pool)?;
    result.set_item("score", score_to_dict(py, sol.score)?)?;
    Ok(())
}

fn report_to_dict<'py>(py: Python<'py>, report: SolverReport) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(py);
    result.set_item("status", status_str(report.status))?;
    result.set_item(
        "bounded_incumbent",
        report.status == SolverStatus::BoundedIncumbent,
    )?;
    result.set_item(
        "optimality_proven",
        matches!(report.status, SolverStatus::Optimal | SolverStatus::Unpayable),
    )?;
    result.set_item("visits", report.visits)?;
    result.set_item("budget_exceeded", report.budget_exceeded)?;
    if let Some(sol) = report.solution {
        populate_solution_dict(py, &result, sol)?;
    }
    Ok(result)
}

fn complex_report_to_dict<'py>(
    py: Python<'py>,
    report: ComplexManaReport,
) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(py);
    result.set_item("status", status_str(report.status))?;
    result.set_item(
        "bounded_incumbent",
        report.status == SolverStatus::BoundedIncumbent,
    )?;
    result.set_item(
        "optimality_proven",
        matches!(report.status, SolverStatus::Optimal | SolverStatus::Unpayable),
    )?;
    result.set_item("visits", report.visits)?;
    result.set_item("branches_explored", report.branches_explored)?;
    result.set_item("budget_exceeded", report.budget_exceeded)?;
    if let Some(sol) = report.solution {
        populate_solution_dict(py, &result, sol.solver)?;
        let assists = PyList::empty(py);
        for step in sol.assists {
            let ad = PyDict::new(py);
            ad.set_item("source_id", step.source_id)?;
            ad.set_item("kind", assist_kind_str(step.kind))?;
            ad.set_item("paid_color", step.paid_color)?;
            assists.append(ad)?;
        }
        result.set_item("assists", assists)?;
        result.set_item("phyrexian_life", sol.phyrexian_life)?;
        result.set_item("assist_penalty", sol.assist_penalty)?;
    }
    Ok(result)
}

#[pyfunction]
#[pyo3(signature = (pool, sources, primary, followups=None, scarcity=None, life_budget=None, max_life_loss=None, visit_limit=None))]
#[allow(clippy::too_many_arguments)]
pub fn solve_mana_plan<'py>(
    py: Python<'py>,
    pool: &Bound<'py, PyAny>,
    sources: &Bound<'py, PyList>,
    primary: &Bound<'py, PyDict>,
    followups: Option<&Bound<'py, PyList>>,
    scarcity: Option<&Bound<'py, PyAny>>,
    life_budget: Option<i64>,
    max_life_loss: Option<i64>,
    visit_limit: Option<usize>,
) -> PyResult<Bound<'py, PyDict>> {
    let pool = extract_pool(pool)?;
    let sources = extract_sources(sources)?;
    let primary = extract_demand(primary)?;
    let followups = extract_followups(followups)?;
    let scarcity = match scarcity {
        Some(v) => extract_scarcity(v)?,
        None => [1, 1, 1, 1, 1, 0],
    };
    let visit_limit = visit_limit.unwrap_or(mana_solver::VISIT_LIMIT);
    let report = py.detach(|| {
        mana_solver::solve_mana_plan_with_visit_limit(
            pool,
            &sources,
            primary,
            &followups,
            scarcity,
            life_budget,
            max_life_loss,
            visit_limit,
        )
    });
    report_to_dict(py, report)
}

#[pyfunction]
#[pyo3(signature = (pool, initial_snow, sources, cost, assists=None, followups=None, scarcity=None, life_budget=None, max_life_loss=None, visit_limit=None))]
#[allow(clippy::too_many_arguments)]
pub fn solve_complex_mana_plan_with_visit_limit<'py>(
    py: Python<'py>,
    pool: &Bound<'py, PyAny>,
    initial_snow: &Bound<'py, PyAny>,
    sources: &Bound<'py, PyList>,
    cost: &Bound<'py, PyDict>,
    assists: Option<&Bound<'py, PyList>>,
    followups: Option<&Bound<'py, PyList>>,
    scarcity: Option<&Bound<'py, PyAny>>,
    life_budget: Option<i64>,
    max_life_loss: Option<i64>,
    visit_limit: Option<usize>,
) -> PyResult<Bound<'py, PyDict>> {
    let pool = extract_pool(pool)?;
    let initial_snow = extract_pool(initial_snow)?;
    let sources = extract_sources(sources)?;
    let cost = extract_complex_cost(cost)?;
    let assists = extract_assists(assists)?;
    let followups = extract_followups(followups)?;
    let scarcity = match scarcity {
        Some(v) => extract_scarcity(v)?,
        None => [1, 1, 1, 1, 1, 0],
    };
    let visit_limit = visit_limit.unwrap_or(mana_solver::VISIT_LIMIT);
    let report = py.detach(|| {
        mana_solver::solve_complex_mana_plan_with_visit_limit(
            pool,
            initial_snow,
            &sources,
            &cost,
            &assists,
            &followups,
            scarcity,
            life_budget,
            max_life_loss,
            visit_limit,
        )
    });
    complex_report_to_dict(py, report)
}

type QuoteKey = (Pool, i64, Pool, Pool, Vec<u16>, Option<i64>);

#[pyclass(frozen)]
pub struct PreparedManaSolverQuote {
    sources: Vec<SolverSource>,
    by_object_id: HashMap<String, u16>,
    memo: Mutex<HashMap<QuoteKey, Option<bool>>>,
}

#[pymethods]
impl PreparedManaSolverQuote {
    #[new]
    fn new(sources: &Bound<'_, PyList>, object_ids: Vec<String>) -> PyResult<Self> {
        let parsed = extract_sources(sources)?;
        if parsed.len() != object_ids.len() {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "sources and object_ids must have equal length",
            ));
        }
        let mut by_object_id = HashMap::with_capacity(object_ids.len());
        for (src, oid) in parsed.iter().zip(object_ids.into_iter()) {
            by_object_id.insert(oid, src.id);
        }
        Ok(Self {
            sources: parsed,
            by_object_id,
            memo: Mutex::new(HashMap::new()),
        })
    }

    #[pyo3(signature = (pool, demand, excluded=None, life_budget=None))]
    fn payable(
        &self,
        py: Python<'_>,
        pool: &Bound<'_, PyAny>,
        demand: &Bound<'_, PyDict>,
        excluded: Option<Vec<String>>,
        life_budget: Option<i64>,
    ) -> PyResult<Option<bool>> {
        let pool = extract_pool(pool)?;
        let demand = extract_demand(demand)?;
        let mut excluded_ids: Vec<u16> = excluded
            .unwrap_or_default()
            .into_iter()
            .filter_map(|oid| self.by_object_id.get(&oid).copied())
            .collect();
        excluded_ids.sort_unstable();
        excluded_ids.dedup();
        let key: QuoteKey = (
            demand.fixed,
            demand.generic,
            demand.reserve,
            pool,
            excluded_ids.clone(),
            life_budget,
        );
        if let Ok(guard) = self.memo.lock() {
            if let Some(&cached) = guard.get(&key) {
                return Ok(cached);
            }
        }
        let filtered: Vec<SolverSource> = if excluded_ids.is_empty() {
            self.sources.clone()
        } else {
            self.sources
                .iter()
                .filter(|s| excluded_ids.binary_search(&s.id).is_err())
                .cloned()
                .collect()
        };
        let report = py.detach(|| {
            mana_solver::solve_mana_plan_with_report(
                pool,
                &filtered,
                demand,
                &[],
                [1, 1, 1, 1, 1, 0],
                life_budget,
                None,
            )
        });
        // A bounded incumbent still proves a legal payment exists.
        let result = match report.status {
            SolverStatus::Optimal | SolverStatus::BoundedIncumbent => Some(true),
            SolverStatus::Unpayable => Some(false),
            SolverStatus::BudgetExceeded => None,
        };
        if let Ok(mut guard) = self.memo.lock() {
            if guard.len() < 4096 {
                guard.insert(key, result);
            }
        }
        Ok(result)
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("MANA_SOLVER_ABI", mana_solver::MANA_SOLVER_ABI)?;
    module.add("MANA_SOLVER_STATUS_BOUNDED_INCUMBENT", "bounded_incumbent")?;
    module.add_function(wrap_pyfunction!(solve_mana_plan, module)?)?;
    module.add_function(wrap_pyfunction!(
        solve_complex_mana_plan_with_visit_limit,
        module
    )?)?;
    module.add_class::<PreparedManaSolverQuote>()?;
    Ok(())
}
