//! Thin Python transport adapter for the same native game used by the runner.

use crate::game::policy::{PilotError, Policy, PolicyVersion};
use crate::game::state::{DeckSetup, SeatId, Snapshot};
use crate::game::view::browser;
use crate::game::wire::Viewer;
use crate::game::{Catalog, Game};
use pyo3::{exceptions::PyRuntimeError, prelude::*, types::PyBytes};

use serde_json::json;
use std::{
    collections::BTreeMap,
    sync::{Arc, Mutex},
};

#[pyclass(frozen)]
struct NativeGameCatalog {
    catalog: Arc<Catalog>,
}

#[pyclass(frozen)]
struct NativeGame {
    game: Mutex<Game>,
    pilots: Mutex<BTreeMap<SeatId, Policy>>,
}

impl NativeGame {
    fn from_game(game: Game) -> Self {
        Self {
            game: Mutex::new(game),
            pilots: Mutex::new(BTreeMap::new()),
        }
    }
}

#[pymethods]
impl NativeGameCatalog {
    #[new]
    fn new(py: Python<'_>, data: Vec<u8>) -> PyResult<Self> {
        py.detach(move || {
            let catalog = Catalog::from_json(&data).map_err(py_error)?;
            Ok(Self {
                catalog: Arc::new(catalog),
            })
        })
    }

    fn fingerprint(&self) -> &str {
        self.catalog.fingerprint()
    }

    fn card_snapshot(&self) -> (&str, &str) {
        let provenance = self.catalog.provenance();
        (
            &provenance.oracle_source_sha256,
            &provenance.rulings_source_sha256,
        )
    }

    fn create(&self, py: Python<'_>, setup: Vec<u8>) -> PyResult<NativeGame> {
        py.detach(move || {
            let setup: DeckSetup = serde_json::from_slice(&setup).map_err(py_error)?;
            let game = Game::create(Arc::clone(&self.catalog), setup).map_err(py_error)?;
            Ok(NativeGame::from_game(game))
        })
    }

    fn restore(&self, py: Python<'_>, snapshot: Vec<u8>) -> PyResult<NativeGame> {
        py.detach(move || {
            let snapshot: Snapshot = serde_json::from_slice(&snapshot).map_err(py_error)?;
            let game = Game::restore(Arc::clone(&self.catalog), snapshot).map_err(py_error)?;
            Ok(NativeGame::from_game(game))
        })
    }
}

#[pymethods]
impl NativeGame {
    /// Install the trusted Local AI policy for a registered system seat.
    fn _configure_pilot(
        &self,
        py: Python<'_>,
        seat: u16,
        seed: u64,
        version: &str,
    ) -> PyResult<()> {
        py.detach(|| {
            let seat = SeatId(seat);
            let version = PolicyVersion::from_id(version)
                .ok_or_else(|| py_error("Unknown native policy version"))?;
            self.pilots
                .lock()
                .map_err(py_error)?
                .entry(seat)
                .or_insert_with(|| Policy::with_version(seat, seed, version));
            Ok(())
        })
    }

    /// Apply at most one scheduled Local AI response using scoped Rust policy.
    fn _pilot_step(&self, py: Python<'_>) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(|| {
            let mut game = self.game.lock().map_err(py_error)?;
            let mut pilots = self.pilots.lock().map_err(py_error)?;
            let next = game
                .decision_owner()
                .and_then(|seat| pilots.get_mut(&seat).map(|pilot| (seat, pilot)));
            let result = if let Some((seat, policy)) = next {
                match game.submit_pilot(seat, policy) {
                    Ok(Some(transition)) => json!({
                        "ok": true, "advanced": true, "revision": transition.revision,
                        "status": if game.is_over() {"complete"} else {"active"},
                    }),
                    Ok(None) => json!({"ok": true, "advanced": false}),
                    Err(PilotError::Authority(error) | PilotError::Observation(error)) => {
                        json!({"ok": false, "code": error.code})
                    }
                    Err(PilotError::Policy(_)) => json!({"ok": false, "code": "policy_stopped"}),
                }
            } else {
                json!({"ok": true, "advanced": false})
            };
            encode(&result)
        })?;
        Ok(PyBytes::new(py, &bytes).unbind())
    }

    /// Translate a filtered native read into the existing application's wire vocabulary.
    #[pyo3(signature = (seat=None))]
    fn observe(&self, py: Python<'_>, seat: Option<u16>) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(|| {
            let game = self.game.lock().map_err(py_error)?;
            let viewer = seat.map_or(Viewer::Spectator, |seat| Viewer::Seat(SeatId(seat)));
            let view = game.observe(viewer).map_err(py_error)?;
            encode(&browser::capture(&view).map_err(py_error)?)
        })?;
        Ok(PyBytes::new(py, &bytes).unbind())
    }

    /// The pilot comes from the trusted transport. The request body carries choice data only.
    fn submit(&self, py: Python<'_>, seat: u16, data: Vec<u8>) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(|| {
            let mut game = self.game.lock().map_err(py_error)?;
            let result = browser::submit(&mut game, SeatId(seat), &data);
            match result {
                Ok(result) => encode(&result),
                Err(error) => encode(&json!({"ok": false, "code": error.code})),
            }
        })?;
        Ok(PyBytes::new(py, &bytes).unbind())
    }

    fn quote_payment(&self, py: Python<'_>, seat: u16, data: Vec<u8>) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(|| {
            let game = self.game.lock().map_err(py_error)?;
            match browser::quote_payment(&game, SeatId(seat), &data) {
                Ok(result) => encode(&result),
                Err(error) => encode(&json!({"ok": false, "code": error.code})),
            }
        })?;
        Ok(PyBytes::new(py, &bytes).unbind())
    }

    /// Read compact activity rows through the same scoped native owner.
    #[pyo3(signature = (seat, after, limit, newest, before=None))]
    fn activity(
        &self,
        py: Python<'_>,
        seat: Option<u16>,
        after: u64,
        limit: usize,
        newest: bool,
        before: Option<u64>,
    ) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(|| {
            let game = self.game.lock().map_err(py_error)?;
            let viewer = seat.map_or(Viewer::Spectator, |seat| Viewer::Seat(SeatId(seat)));
            encode(
                &game
                    .event_page(viewer, after, limit, newest, before)
                    .map_err(py_error)?,
            )
        })?;
        Ok(PyBytes::new(py, &bytes).unbind())
    }

    /// Authoritative private save bytes. This operation has no network endpoint.
    fn _snapshot(&self, py: Python<'_>) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(|| {
            let game = self.game.lock().map_err(py_error)?;
            encode(&game.snapshot())
        })?;
        Ok(PyBytes::new(py, &bytes).unbind())
    }
}

fn encode<T: serde::Serialize + ?Sized>(value: &T) -> PyResult<Vec<u8>> {
    serde_json::to_vec(value).map_err(py_error)
}

fn py_error(error: impl std::fmt::Display) -> PyErr {
    PyRuntimeError::new_err(error.to_string())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<NativeGameCatalog>()?;
    module.add_class::<NativeGame>()?;
    Ok(())
}
