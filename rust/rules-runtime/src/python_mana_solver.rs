//! PyO3 bridge for the unified lex-scored mana solver (`MANA_SOLVER_ABI = 1`).

use std::collections::HashMap;
use std::sync::Mutex;

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyTuple};

use crate::mana_search::Pool;
use crate::mana_solver::{
    self, FollowupDemand, PlanScore, SolverDemand, SolverMode, SolverOutcome, SolverSource,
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

fn score_to_dict<'py>(py: Python<'py>, score: PlanScore) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    d.set_item("missed_followup_weight", score.missed_followup_weight)?;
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

fn outcome_to_dict<'py>(py: Python<'py>, outcome: SolverOutcome) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(py);
    match outcome {
        SolverOutcome::Optimal(sol) => {
            result.set_item("status", "optimal")?;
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
        }
        SolverOutcome::Unpayable => {
            result.set_item("status", "unpayable")?;
        }
        SolverOutcome::BudgetExceeded => {
            result.set_item("status", "budget_exceeded")?;
        }
    }
    Ok(result)
}

#[pyfunction]
#[pyo3(signature = (pool, sources, primary, followups=None, scarcity=None, life_budget=None, max_life_loss=None))]
pub fn solve_mana_plan<'py>(
    py: Python<'py>,
    pool: &Bound<'py, PyAny>,
    sources: &Bound<'py, PyList>,
    primary: &Bound<'py, PyDict>,
    followups: Option<&Bound<'py, PyList>>,
    scarcity: Option<&Bound<'py, PyAny>>,
    life_budget: Option<i64>,
    max_life_loss: Option<i64>,
) -> PyResult<Bound<'py, PyDict>> {
    let pool = extract_pool(pool)?;
    let sources = extract_sources(sources)?;
    let primary = extract_demand(primary)?;
    let followups = extract_followups(followups)?;
    let scarcity = match scarcity {
        Some(v) => extract_scarcity(v)?,
        None => [1, 1, 1, 1, 1, 0],
    };
    let outcome = py.detach(|| {
        mana_solver::solve_mana_plan(
            pool,
            &sources,
            primary,
            &followups,
            scarcity,
            life_budget,
            max_life_loss,
        )
    });
    outcome_to_dict(py, outcome)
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
        let outcome = py.detach(|| {
            mana_solver::solve_mana_plan(
                pool,
                &filtered,
                demand,
                &[],
                [1, 1, 1, 1, 1, 0],
                life_budget,
                None,
            )
        });
        let result = match outcome {
            SolverOutcome::Optimal(_) => Some(true),
            SolverOutcome::Unpayable => Some(false),
            SolverOutcome::BudgetExceeded => None,
        };
        if let Ok(mut guard) = self.memo.lock() {
            if guard.len() < 4096 {
                guard.insert(key, result);
            }
        }
        Ok(result)
    }
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("MANA_SOLVER_ABI", mana_solver::MANA_SOLVER_ABI)?;
    module.add_function(wrap_pyfunction!(solve_mana_plan, module)?)?;
    module.add_class::<PreparedManaSolverQuote>()?;
    Ok(())
}
