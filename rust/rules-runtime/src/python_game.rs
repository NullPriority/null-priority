//! Thin Python transport adapter for the same native game used by the runner.

use crate::game::policy::{ExpectedPolicy, PilotError, Policy, PolicyCheckpoint, PolicyVersion};
use crate::game::state::{DeckSetup, SeatId, Snapshot};
use crate::game::view::browser;
use crate::game::wire::Viewer;
use crate::game::{Catalog, Game};
use pyo3::{exceptions::PyRuntimeError, prelude::*, types::PyBytes};

use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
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
    pilots: Mutex<BTreeMap<SeatId, ConfiguredPilot>>,
    catalog_fingerprint: String,
}

struct ConfiguredPilot {
    config_epoch: u64,
    preset: PolicyVersion,
    policy: Policy,
}

#[derive(Deserialize, Serialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
struct PilotBinding {
    game_id: String,
    catalog_fingerprint: String,
    revision: u64,
    turn: u64,
    snapshot_digest: [u8; 32],
}

impl PilotBinding {
    fn new(snapshot: &Snapshot, bytes: &[u8], catalog_fingerprint: &str) -> Self {
        let state = snapshot.state();
        Self {
            game_id: state.game_id().to_owned(),
            catalog_fingerprint: catalog_fingerprint.to_owned(),
            revision: state.revision(),
            turn: state.turn_sequence(),
            snapshot_digest: digest(&SHA256, bytes)
                .as_ref()
                .try_into()
                .expect("SHA-256 always returns 32 bytes"),
        }
    }
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct PilotBundle {
    version: u32,
    binding: PilotBinding,
    seats: BTreeMap<SeatId, PolicyCheckpoint>,
}

impl PilotBundle {
    const VERSION: u32 = 1;

    fn restore(
        bytes: &[u8],
        binding: PilotBinding,
        configurations: Vec<(u16, String, u64)>,
    ) -> Option<BTreeMap<SeatId, ConfiguredPilot>> {
        let bundle: Self = serde_json::from_slice(bytes).ok()?;
        if bundle.version != Self::VERSION
            || bundle.binding != binding
            || bundle.seats.len() != configurations.len()
        {
            return None;
        }
        let mut seats = bundle.seats;
        let mut restored = BTreeMap::new();
        for (seat, preset, config_epoch) in configurations {
            let seat = SeatId(seat);
            let preset = PolicyVersion::from_id(&preset)?;
            let checkpoint = seats.remove(&seat)?;
            let policy = Policy::restore(
                checkpoint,
                ExpectedPolicy {
                    seat,
                    preset,
                    config_epoch,
                },
                binding.turn,
            )
            .ok()?;
            restored.insert(
                seat,
                ConfiguredPilot {
                    config_epoch,
                    preset,
                    policy,
                },
            );
        }
        seats.is_empty().then_some(restored)
    }
}

impl NativeGame {
    fn from_game(game: Game, catalog_fingerprint: &str) -> Self {
        Self {
            game: Mutex::new(game),
            pilots: Mutex::new(BTreeMap::new()),
            catalog_fingerprint: catalog_fingerprint.to_owned(),
        }
    }

    fn snapshot_parts(
        &self,
        include_pilots: bool,
    ) -> PyResult<(Snapshot, Vec<u8>, Option<Vec<u8>>)> {
        let game = self.game.lock().map_err(py_error)?;
        let snapshot = game.snapshot();
        let bytes = encode(&snapshot)?;
        let companion = if include_pilots {
            let pilots = self.pilots.lock().map_err(py_error)?;
            if pilots.is_empty() {
                None
            } else {
                let binding = PilotBinding::new(&snapshot, &bytes, &self.catalog_fingerprint);
                let seats = pilots
                    .iter()
                    .map(|(seat, pilot)| (*seat, pilot.policy.checkpoint(pilot.config_epoch)))
                    .collect();
                Some(encode(&PilotBundle {
                    version: PilotBundle::VERSION,
                    binding,
                    seats,
                })?)
            }
        } else {
            None
        };
        Ok((snapshot, bytes, companion))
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

    fn profile(&self) -> &str {
        &self.catalog.provenance().profile
    }

    fn schema_version(&self) -> u16 {
        self.catalog.schema_version()
    }

    fn supports_priority_controls(&self) -> bool {
        self.catalog.provenance().profile == "commander_review"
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
            Ok(NativeGame::from_game(game, self.catalog.fingerprint()))
        })
    }

    fn restore(&self, py: Python<'_>, snapshot: Vec<u8>) -> PyResult<NativeGame> {
        py.detach(move || {
            let snapshot: Snapshot = serde_json::from_slice(&snapshot).map_err(py_error)?;
            let game = Game::restore(Arc::clone(&self.catalog), snapshot).map_err(py_error)?;
            Ok(NativeGame::from_game(game, self.catalog.fingerprint()))
        })
    }

    /// Restore the verified Game independently and install the private pilot pair only as a whole.
    #[pyo3(signature = (snapshot, companion, configurations))]
    fn _restore_bundle(
        &self,
        py: Python<'_>,
        snapshot: Vec<u8>,
        companion: Option<Vec<u8>>,
        configurations: Vec<(u16, String, u64)>,
    ) -> PyResult<(NativeGame, bool)> {
        py.detach(move || {
            let game_snapshot: Snapshot = serde_json::from_slice(&snapshot).map_err(py_error)?;
            let binding = (!configurations.is_empty())
                .then(|| PilotBinding::new(&game_snapshot, &snapshot, self.catalog.fingerprint()));
            let game = Game::restore(Arc::clone(&self.catalog), game_snapshot).map_err(py_error)?;
            let mut handle = NativeGame::from_game(game, self.catalog.fingerprint());
            let Some(binding) = binding else {
                return Ok((handle, true));
            };
            if let Some(pilots) =
                companion.and_then(|bytes| PilotBundle::restore(&bytes, binding, configurations))
            {
                handle.pilots = Mutex::new(pilots);
                Ok((handle, true))
            } else {
                Ok((handle, false))
            }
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
        config_epoch: u64,
    ) -> PyResult<()> {
        py.detach(|| {
            let seat = SeatId(seat);
            let version = PolicyVersion::from_id(version)
                .ok_or_else(|| py_error("Unknown native policy version"))?;
            let mut pilots = self.pilots.lock().map_err(py_error)?;
            if let Some(configured) = pilots.get(&seat) {
                if configured.config_epoch != config_epoch || configured.preset != version {
                    return Err(py_error("The native policy seat is already configured"));
                }
                return Ok(());
            }
            pilots.insert(
                seat,
                ConfiguredPilot {
                    config_epoch,
                    preset: version,
                    policy: Policy::with_version(seat, seed, version),
                },
            );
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
                match game.submit_pilot(seat, &mut policy.policy) {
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
    #[pyo3(signature = (seat=None, include_events=false))]
    fn observe(
        &self,
        py: Python<'_>,
        seat: Option<u16>,
        include_events: bool,
    ) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(|| {
            let game = self.game.lock().map_err(py_error)?;
            let viewer = seat.map_or(Viewer::Spectator, |seat| Viewer::Seat(SeatId(seat)));
            let view = game.observe(viewer).map_err(py_error)?;
            let mut capture = browser::capture(&view).map_err(py_error)?;
            if include_events {
                let page = game
                    .event_page(viewer, 0, 24, true, None)
                    .map_err(py_error)?;
                capture["events"] = json!(page.packet_tail(0));
            }
            encode(&capture)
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

    #[pyo3(signature = (seat, seats, settings, legacy_nonce))]
    fn _priority_holds(
        &self,
        py: Python<'_>,
        seat: u16,
        seats: Vec<String>,
        settings: Option<Vec<u8>>,
        legacy_nonce: String,
    ) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(move || {
            let mut game = self.game.lock().map_err(py_error)?;
            match browser::priority_holds(
                &mut game,
                SeatId(seat),
                &seats,
                settings.as_deref(),
                &legacy_nonce,
            ) {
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

    /// Pair authoritative Game data with strategy-only memory under the owner lock order.
    fn _snapshot_bundle(&self, py: Python<'_>) -> PyResult<(Py<PyBytes>, Option<Py<PyBytes>>)> {
        let (_, snapshot, companion) = py.detach(|| self.snapshot_parts(true))?;
        Ok((
            PyBytes::new(py, &snapshot).unbind(),
            companion.map(|bytes| PyBytes::new(py, &bytes).unbind()),
        ))
    }

    /// Bind closed rewind metadata to the exact captured private state and pilot companion.
    fn _snapshot_record(
        &self,
        py: Python<'_>,
        include_pilots: bool,
    ) -> PyResult<(Py<PyBytes>, Option<Py<PyBytes>>, Py<PyBytes>)> {
        let (bytes, companion, boundary) = py.detach(|| {
            let (snapshot, bytes, companion) = self.snapshot_parts(include_pilots)?;
            let anchor = snapshot.timeline_anchor();
            let (phase, step) = browser::step_name(anchor.turn.step);
            let labels = snapshot.state().players();
            let seat = |id: SeatId| {
                labels
                    .get(usize::from(id.0))
                    .map(|player| player.label.as_str())
            };
            let boundary = encode(&serde_json::json!({
                "revision": anchor.revision, "turn": anchor.turn.number,
                "active_seat": seat(anchor.turn.active), "phase": phase, "step": step,
                "seat": anchor.decision_owner.and_then(seat), "decision": anchor.decision_kind,
                "decision_id": anchor.decision_id.map(|id| id.0),
            }))?;
            Ok::<_, PyErr>((bytes, companion, boundary))
        })?;
        Ok((
            PyBytes::new(py, &bytes).unbind(),
            companion.map(|data| PyBytes::new(py, &data).unbind()),
            PyBytes::new(py, &boundary).unbind(),
        ))
    }

    fn _fork_timeline(&self, py: Python<'_>, epoch: u64) -> PyResult<()> {
        py.detach(|| {
            self.game
                .lock()
                .map_err(py_error)?
                .fork_timeline(epoch)
                .map_err(py_error)
        })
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
