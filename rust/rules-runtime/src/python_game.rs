//! Thin Python transport adapter for the same native game used by the runner.

use crate::game::artifacts::{ArtifactError, CapabilityProfile};
use crate::game::authority::Capabilities;
use crate::game::policy::{ExpectedPolicy, PilotError, Policy, PolicyCheckpoint, PolicyVersion};
use crate::game::scheduler::{self, PriorityEdit};
use crate::game::state::{DeckSetup, RegisteredMatchSetup, SeatId, Snapshot};
use crate::game::view::motion::{self, VisibleBoundary};
use crate::game::view::{Observation, browser};
use crate::game::wire::{Command, Error, Viewer};
use crate::game::{Catalog, Game, Transition};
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
    capabilities: Mutex<Capabilities>,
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

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct PilotAdvance {
    seat: SeatId,
    preset: String,
    config_epoch: u64,
    memory: PolicyCheckpoint,
}

#[pyclass(frozen, name = "_NativeProjectionCursor")]
struct NativeProjectionCursor {
    boundary: Arc<VisibleBoundary>,
}

#[derive(Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum RecordedInput {
    Command {
        command: Command,
        pilot: Option<PilotAdvance>,
    },
    Priority {
        seat: SeatId,
        edit: PriorityEdit,
    },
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
    fn pilot_response(&self, retain: bool) -> PyResult<(Vec<u8>, Option<Vec<u8>>)> {
        let mut game = self.game.lock().map_err(py_error)?;
        let mut pilots = self.pilots.lock().map_err(py_error)?;
        let next = game
            .decision_owner()
            .and_then(|seat| pilots.get_mut(&seat).map(|pilot| (seat, pilot)));
        let Some((seat, policy)) = next else {
            return Ok((encode(&json!({"ok": true, "advanced": false}))?, None));
        };
        match game.submit_pilot_with_command(seat, &mut policy.policy) {
            Ok(Some((command, transition))) => {
                self.capabilities.lock().map_err(py_error)?.invalidate();
                let retained = retain
                    .then(|| {
                        encode(&RecordedInput::Command {
                            command,
                            pilot: Some(PilotAdvance {
                                seat,
                                preset: policy.preset.id().to_owned(),
                                config_epoch: policy.config_epoch,
                                memory: policy.policy.checkpoint(policy.config_epoch),
                            }),
                        })
                    })
                    .transpose()?;
                Ok((
                    encode(
                        &json!({"ok": true, "advanced": true, "revision": transition.revision,
                    "status": if game.is_over() {"complete"} else {"active"}}),
                    )?,
                    retained,
                ))
            }
            Ok(None) => Ok((encode(&json!({"ok": true, "advanced": false}))?, None)),
            Err(PilotError::Authority(error) | PilotError::Observation(error)) => {
                Ok((encode(&json!({"ok": false, "code": error.code}))?, None))
            }
            Err(PilotError::Policy(_)) => Ok((
                encode(&json!({"ok": false, "code": "policy_stopped"}))?,
                None,
            )),
        }
    }

    fn priority_response(
        &self,
        seat: SeatId,
        seats: &[String],
        settings: Option<&[u8]>,
        legacy_nonce: &str,
        retain: bool,
    ) -> PyResult<(Vec<u8>, Option<Vec<u8>>)> {
        let mut game = self.game.lock().map_err(py_error)?;
        match browser::priority_holds_recorded(&mut game, seat, seats, settings, legacy_nonce) {
            Ok((value, edit)) => Ok((
                encode(&value)?,
                edit.filter(|_| retain)
                    .map(|edit| encode(&RecordedInput::Priority { seat, edit }))
                    .transpose()?,
            )),
            Err(error) => Ok((encode(&json!({"ok": false, "code": error.code}))?, None)),
        }
    }

    fn from_game(game: Game, catalog_fingerprint: &str) -> Self {
        Self {
            game: Mutex::new(game),
            capabilities: Mutex::new(Capabilities::default()),
            pilots: Mutex::new(BTreeMap::new()),
            catalog_fingerprint: catalog_fingerprint.to_owned(),
        }
    }

    fn add_capability(
        &self,
        view: &Observation,
        capture: &mut serde_json::Value,
        seat: Option<u16>,
        principal: Option<&str>,
        rebind: bool,
    ) -> PyResult<()> {
        let (Some(principal), Some(seat)) = (principal, seat) else {
            return Ok(());
        };
        let seat = SeatId(seat);
        let mut capabilities = self.capabilities.lock().map_err(py_error)?;
        if rebind {
            capabilities.rebind(seat);
        }
        if let (Some(decision), Some(role)) = (&view.decision, view.decision_role)
            && view.viewer == Viewer::Seat(seat)
            && decision.actor == seat
        {
            capture["decision"]["cap"] = json!(
                capabilities
                    .issue(principal, role, decision)
                    .map_err(py_error)?
            );
        }
        Ok(())
    }

    fn encode_recorded_response(
        result: Result<(serde_json::Value, Command), Error>,
    ) -> PyResult<(Vec<u8>, Option<Vec<u8>>)> {
        match result {
            Ok((value, command)) => Ok((
                encode(&value)?,
                Some(encode(&RecordedInput::Command {
                    command,
                    pilot: None,
                })?),
            )),
            Err(error) => Ok((encode(&json!({"ok": false, "code": error.code}))?, None)),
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
            let catalog =
                load_catalog_for_profile(&data, DEFAULT_CATALOG_PROFILE).map_err(py_error)?;
            Ok(Self { catalog })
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

    /// Trusted catalog identity for immutable private archive binding.
    fn _archive_identity(&self, py: Python<'_>) -> PyResult<Py<PyBytes>> {
        let provenance = self.catalog.provenance();
        let data = encode(&serde_json::json!({
            "fingerprint": self.catalog.fingerprint(),
            "source_revision": provenance.source_revision,
            "profile": provenance.profile,
            "schema_version": self.catalog.schema_version(),
            "rules_source_sha256": provenance.rules_source_sha256,
            "oracle_source_sha256": provenance.oracle_source_sha256,
            "rulings_source_sha256": provenance.rulings_source_sha256,
            "capability_registry_fingerprint": provenance.capability_registry_fingerprint,
            "capability_evidence_fingerprint": provenance.capability_evidence_fingerprint,
            "compiler_version": provenance.compiler_version,
            "card_program_schema_version": provenance.card_program_schema_version,
        }))?;
        Ok(PyBytes::new(py, &data).unbind())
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
            let setup: DeckSetup = decode_json(&setup)?;
            let game = create_game(&self.catalog, setup).map_err(py_error)?;
            Ok(NativeGame::from_game(game, self.catalog.fingerprint()))
        })
    }

    /// Trusted in-process private setup. No hosted command or browser payload routes here.
    fn _create_registered(&self, py: Python<'_>, setup: Vec<u8>) -> PyResult<NativeGame> {
        py.detach(move || {
            let setup: RegisteredMatchSetup = decode_json(&setup)?;
            let game = create_registered_game(&self.catalog, setup).map_err(py_error)?;
            Ok(NativeGame::from_game(game, self.catalog.fingerprint()))
        })
    }

    fn restore(&self, py: Python<'_>, snapshot: Vec<u8>) -> PyResult<NativeGame> {
        py.detach(move || {
            let snapshot: Snapshot = decode_json(&snapshot)?;
            let game = restore_game(&self.catalog, snapshot).map_err(py_error)?;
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
            let game_snapshot: Snapshot = decode_json(&snapshot)?;
            let binding = (!configurations.is_empty())
                .then(|| PilotBinding::new(&game_snapshot, &snapshot, self.catalog.fingerprint()));
            let game = restore_game(&self.catalog, game_snapshot).map_err(py_error)?;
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
        let (value, _) = py.detach(|| self.pilot_response(false))?;
        Ok(PyBytes::new(py, &value).unbind())
    }

    fn _pilot_step_recorded(&self, py: Python<'_>) -> PyResult<(Py<PyBytes>, Option<Py<PyBytes>>)> {
        let (value, record) = py.detach(|| self.pilot_response(true))?;
        Ok(py_record(py, value, record))
    }

    /// Translate a filtered native read into the existing application's wire vocabulary.
    #[pyo3(signature = (seat=None, include_events=false, principal=None))]
    fn observe(
        &self,
        py: Python<'_>,
        seat: Option<u16>,
        include_events: bool,
        principal: Option<&str>,
    ) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(|| {
            let game = self.game.lock().map_err(py_error)?;
            let viewer = viewer_from_seat(seat);
            let (view, mut capture) = observe_browser(&game, viewer).map_err(py_error)?;
            self.add_capability(&view, &mut capture, seat, principal, false)?;
            if include_events {
                capture["events"] = json!(snapshot_event_tail(&game, viewer).map_err(py_error)?);
            }
            encode(&capture)
        })?;
        Ok(PyBytes::new(py, &bytes).unbind())
    }

    /// Scope motion to a previously displayed projection, never to a client event cursor.
    #[pyo3(signature = (seat, cursor, timeline, principal=None, rebind=false))]
    fn _observe_transport(
        &self,
        py: Python<'_>,
        seat: Option<u16>,
        cursor: Option<PyRef<'_, NativeProjectionCursor>>,
        timeline: Option<String>,
        principal: Option<&str>,
        rebind: bool,
    ) -> PyResult<(Py<PyBytes>, Py<NativeProjectionCursor>)> {
        let previous = cursor.map(|cursor| Arc::clone(&cursor.boundary));
        let (payload, boundary) = py.detach(|| {
            let game = self.game.lock().map_err(py_error)?;
            let viewer = viewer_from_seat(seat);
            let (view, mut capture) = observe_browser(&game, viewer).map_err(py_error)?;
            self.add_capability(&view, &mut capture, seat, principal, rebind)?;
            let state = game.trusted_state();
            let boundary = VisibleBoundary::capture(&view, state, timeline);
            let snapshot_events = snapshot_event_tail(&game, viewer).map_err(py_error)?;
            if let Some(previous) = previous
                .as_deref()
                .filter(|previous| boundary.follows(previous))
            {
                let page = game
                    .event_page(viewer, previous.event.0, 200, true, None)
                    .map_err(py_error)?;
                let mut rows = page.packet_tail(previous.event.0);
                motion::attach(
                    previous,
                    &boundary,
                    &view,
                    state,
                    crate::game::events::journal(state),
                    &mut rows,
                );
                capture["events"] = json!(rows);
                capture["snapshot_events"] = json!(snapshot_events);
                capture["motion_from"] = json!(previous.revision);
            } else {
                capture["events"] = json!(snapshot_events);
            }
            Ok::<_, PyErr>((encode(&capture)?, boundary))
        })?;
        Ok((
            PyBytes::new(py, &payload).unbind(),
            Py::new(
                py,
                NativeProjectionCursor {
                    boundary: Arc::new(boundary),
                },
            )?,
        ))
    }

    /// The pilot comes from the trusted transport. The request body carries choice data only.
    fn submit(&self, py: Python<'_>, seat: u16, data: Vec<u8>) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(|| {
            let mut game = self.game.lock().map_err(py_error)?;
            encode_browser_result(browser::submit(&mut game, SeatId(seat), &data))
        })?;
        Ok(PyBytes::new(py, &bytes).unbind())
    }

    fn quote_payment(&self, py: Python<'_>, seat: u16, data: Vec<u8>) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(|| {
            let game = self.game.lock().map_err(py_error)?;
            encode_browser_result(browser::quote_payment(&game, SeatId(seat), &data))
        })?;
        Ok(PyBytes::new(py, &bytes).unbind())
    }

    fn _quote_authorized(
        &self,
        py: Python<'_>,
        seat: u16,
        principal: &str,
        capability: &str,
        data: Vec<u8>,
    ) -> PyResult<Py<PyBytes>> {
        let bytes = py.detach(|| {
            let game = self.game.lock().map_err(py_error)?;
            let capabilities = self.capabilities.lock().map_err(py_error)?;
            let actor = SeatId(seat);
            let result = browser::BrowserResponse::decode(&data, "Invalid payment quote encoding")
                .and_then(|input| {
                    authorize_browser_request(
                        &capabilities,
                        &game,
                        principal,
                        actor,
                        &input,
                        capability,
                    )?;
                    browser::quote_payment_input(&game, actor, input)
                });
            encode_browser_result(result)
        })?;
        Ok(PyBytes::new(py, &bytes).unbind())
    }

    fn _invalidate_capabilities(&self, py: Python<'_>) -> PyResult<()> {
        py.detach(|| {
            self.capabilities.lock().map_err(py_error)?.invalidate();
            Ok(())
        })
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
        let (value, _) = py.detach(|| {
            self.priority_response(
                SeatId(seat),
                &seats,
                settings.as_deref(),
                &legacy_nonce,
                false,
            )
        })?;
        Ok(PyBytes::new(py, &value).unbind())
    }

    fn _priority_holds_recorded(
        &self,
        py: Python<'_>,
        seat: u16,
        seats: Vec<String>,
        settings: Option<Vec<u8>>,
        legacy_nonce: String,
    ) -> PyResult<(Py<PyBytes>, Option<Py<PyBytes>>)> {
        let (value, receipt) = py.detach(|| {
            self.priority_response(
                SeatId(seat),
                &seats,
                settings.as_deref(),
                &legacy_nonce,
                true,
            )
        })?;
        Ok(py_record(py, value, receipt))
    }

    fn _submit_recorded(
        &self,
        py: Python<'_>,
        seat: u16,
        data: Vec<u8>,
    ) -> PyResult<(Py<PyBytes>, Option<Py<PyBytes>>)> {
        let (value, receipt) = py.detach(|| {
            let mut game = self.game.lock().map_err(py_error)?;
            Self::encode_recorded_response(browser::submit_recorded(&mut game, SeatId(seat), &data))
        })?;
        Ok(py_record(py, value, receipt))
    }

    fn _submit_authorized(
        &self,
        py: Python<'_>,
        seat: u16,
        principal: &str,
        capability: &str,
        data: Vec<u8>,
    ) -> PyResult<(Py<PyBytes>, Option<Py<PyBytes>>)> {
        let (value, receipt) = py.detach(|| {
            let mut game = self.game.lock().map_err(py_error)?;
            let mut capabilities = self.capabilities.lock().map_err(py_error)?;
            let actor = SeatId(seat);
            let result =
                browser::BrowserResponse::decode(&data, "Invalid native response encoding")
                    .and_then(|input| {
                        authorize_browser_request(
                            &capabilities,
                            &game,
                            principal,
                            actor,
                            &input,
                            capability,
                        )?;
                        browser::submit_recorded_input(&mut game, actor, input)
                    });
            if result.is_ok() {
                capabilities.consume(actor);
            }
            Self::encode_recorded_response(result)
        })?;
        Ok(py_record(py, value, receipt))
    }

    /// Apply only on a scratch match restored for an authorized rewind.
    fn _replay_recorded(&self, py: Python<'_>, input: Vec<u8>) -> PyResult<()> {
        py.detach(|| {
            let input: RecordedInput = decode_json(&input)?;
            let mut game = self.game.lock().map_err(py_error)?;
            let mut pilots = self.pilots.lock().map_err(py_error)?;
            match input {
                RecordedInput::Command { command, pilot } => {
                    if pilots.contains_key(&command.pilot) != pilot.is_some() {
                        return Err(py_error("The native replay changed its pilot authority"));
                    }
                    if let Some(pilot) = &pilot {
                        let configured = pilots
                            .get(&command.pilot)
                            .ok_or_else(|| py_error("The replay has no configured pilot"))?;
                        if pilot.seat != command.pilot
                            || pilot.config_epoch != configured.config_epoch
                            || pilot.preset != configured.preset.id()
                        {
                            return Err(py_error(
                                "The native replay changed its pilot configuration",
                            ));
                        }
                    }
                    submit_command(&mut game, &command).map_err(py_error)?;
                    if let Some(pilot) = pilot {
                        let configured = pilots
                            .get_mut(&pilot.seat)
                            .ok_or_else(|| py_error("The replay lost its configured pilot"))?;
                        configured.policy = Policy::restore(
                            pilot.memory,
                            ExpectedPolicy {
                                seat: pilot.seat,
                                preset: configured.preset,
                                config_epoch: configured.config_epoch,
                            },
                            game.trusted_state().turn_sequence(),
                        )
                        .map_err(py_error)?;
                    }
                }
                RecordedInput::Priority { seat, edit } => {
                    apply_priority_edit(&mut game, seat, &edit)?;
                }
            }
            Ok(())
        })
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
            let viewer = viewer_from_seat(seat);
            encode(
                &game
                    .event_page(viewer, after, limit, newest, before)
                    .map_err(py_error)?,
            )
        })?;
        Ok(PyBytes::new(py, &bytes).unbind())
    }

    /// Read the configured trace through the same admitted viewer scope.
    #[pyo3(signature = (seat, after, limit, newest, before=None))]
    fn _trace_activity(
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
            let viewer = viewer_from_seat(seat);
            encode(
                &game
                    .trace_page(viewer, after, limit, newest, before)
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
                .map_err(py_error)?;
            self.capabilities.lock().map_err(py_error)?.invalidate();
            Ok(())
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

// Host-operation helpers mirroring `src/bin/np_native.rs`.
// Keep signatures and core `Catalog`/`Game`/`browser` calls aligned until
// `src/game/mod.rs` exposes a shared `game::host` module across both the
// `python` cdylib and the CPython-free `np_native` binary.
const DEFAULT_CATALOG_PROFILE: CapabilityProfile = CapabilityProfile::CommanderReview;

fn decode_json<T: serde::de::DeserializeOwned>(bytes: &[u8]) -> PyResult<T> {
    serde_json::from_slice(bytes).map_err(py_error)
}

fn load_catalog_for_profile(
    bytes: &[u8],
    expected: CapabilityProfile,
) -> Result<Arc<Catalog>, ArtifactError> {
    Catalog::from_json_for(bytes, expected).map(Arc::new)
}

fn create_game(catalog: &Arc<Catalog>, setup: DeckSetup) -> Result<Game, Error> {
    Game::create(Arc::clone(catalog), setup)
}

fn create_registered_game(
    catalog: &Arc<Catalog>,
    setup: RegisteredMatchSetup,
) -> Result<Game, Error> {
    Game::create_registered(Arc::clone(catalog), setup)
}

fn restore_game(catalog: &Arc<Catalog>, snapshot: Snapshot) -> Result<Game, Error> {
    Game::restore(Arc::clone(catalog), snapshot)
}

fn viewer_from_seat(seat: Option<u16>) -> Viewer {
    seat.map_or(Viewer::Spectator, |seat| Viewer::Seat(SeatId(seat)))
}

fn observe_browser(game: &Game, viewer: Viewer) -> Result<(Observation, serde_json::Value), Error> {
    let view = game.observe(viewer)?;
    let capture = browser::capture(&view)?;
    Ok((view, capture))
}

fn snapshot_event_tail(game: &Game, viewer: Viewer) -> Result<Vec<serde_json::Value>, Error> {
    let page = game.event_page(viewer, 0, 24, true, None)?;
    Ok(page.packet_tail(0))
}

fn submit_command(game: &mut Game, command: &Command) -> Result<Transition, Error> {
    game.submit(command)
}

fn apply_priority_edit(game: &mut Game, seat: SeatId, edit: &PriorityEdit) -> PyResult<()> {
    let viewer = Viewer::Seat(seat);
    let before = game.priority_status(viewer).map_err(py_error)?;
    let after = game.edit_priority(viewer, edit).map_err(py_error)?;
    if before.policy_revision == after.policy_revision {
        return Err(py_error("The recorded priority change was not applied"));
    }
    Ok(())
}

fn authorize_browser_request(
    capabilities: &Capabilities,
    game: &Game,
    principal: &str,
    actor: SeatId,
    input: &browser::BrowserResponse,
    capability: &str,
) -> Result<(), Error> {
    capabilities.authorize(
        principal,
        actor,
        (
            game.trusted_state().revision(),
            scheduler::decision_role(game.trusted_state(), actor)?,
        ),
        input.expected_revision,
        input.decision_id,
        input.offer_id,
        capability,
    )
}

fn encode_browser_result(result: Result<serde_json::Value, Error>) -> PyResult<Vec<u8>> {
    match result {
        Ok(value) => encode(&value),
        Err(error) => encode(&json!({"ok": false, "code": error.code})),
    }
}

fn py_record(
    py: Python<'_>,
    value: Vec<u8>,
    record: Option<Vec<u8>>,
) -> (Py<PyBytes>, Option<Py<PyBytes>>) {
    (
        PyBytes::new(py, &value).unbind(),
        record.map(|bytes| PyBytes::new(py, &bytes).unbind()),
    )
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
