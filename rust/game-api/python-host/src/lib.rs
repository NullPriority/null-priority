//! Python transport boundary for the experimental resident Rust match (`null-priority-python-host`).
//!
//! - **Owns**: The `_null_priority_resident` PyO3 `cdylib` adapter wrapping resident
//!   `null-priority-game-api` matches, lobby prep, and HTTP/error status mapping.
//! - **Consumers**: Python `server/` host integration for experimental resident matches.
//! - **Permitted dependencies**: `null-priority-game-api`, `pyo3` (`extension-module`), and
//!   `serde_json`.
//! - **Public entry points**: `_null_priority_resident` Python extension module and its
//!   resident match `#[pyclass]` handle.
//! - **Invariants**: Zero rules logic in the adapter; membership changes fail closed (403);
//!   closed/poisoned/unavailable matches fail closed (503).
//! - **Exact focused tests**: `cargo check -p null-priority-python-host` and resident host tests
//!   in `tests/`.
//! - **Compatibility contracts**: Rust 2024 edition targeting MSRV 1.101; `cdylib` named
//!   `_null_priority_resident` (Python 3.12).

mod prepared_lobby;
mod quiet_rules;

use crate::quiet_rules::QuietRules;
use null_priority_game_api::{
    BrowserCommandAuth, CommandResponse, HttpFailure, NativePriorityGame, NativePriorityRules,
    PreparedPassRules, ResidentBrowserView, submit_command,
};
use pyo3::{exceptions::PyRuntimeError, prelude::*, types::PyBytes};
use serde_json::{Value, json};
use std::{fmt, path::PathBuf, sync::Mutex};

/// Typed error surface for the resident PyO3 host adapter.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum ResidentMatchError {
    ClosedOrInactive,
    Unavailable,
    LockPoisoned,
    SerializationFailed,
    MembershipChangedCommand,
    MembershipChangedProjection,
}

impl ResidentMatchError {
    const fn status_code(self) -> u16 {
        match self {
            Self::MembershipChangedCommand | Self::MembershipChangedProjection => 403,
            Self::ClosedOrInactive
            | Self::Unavailable
            | Self::LockPoisoned
            | Self::SerializationFailed => 503,
        }
    }

    fn into_http_failure(self) -> HttpFailure {
        HttpFailure {
            status: self.status_code(),
            detail: self.to_string(),
        }
    }
}

impl fmt::Display for ResidentMatchError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::ClosedOrInactive => "The resident match is unavailable or inactive",
            Self::Unavailable | Self::LockPoisoned | Self::SerializationFailed => {
                "Resident game is unavailable"
            }
            Self::MembershipChangedCommand => "Game membership changed before command admission",
            Self::MembershipChangedProjection => "Game membership changed before projection",
        })
    }
}

impl std::error::Error for ResidentMatchError {}

#[pyclass]
struct ResidentMatch {
    inner: Mutex<Option<OwnedMatch>>,
}

struct OwnedMatch {
    game_id: String,
    game: NativePriorityGame<Box<dyn NativePriorityRules + Send>>,
    auth: BrowserCommandAuth,
    views: ResidentBrowserView,
}

#[pymethods]
impl ResidentMatch {
    #[new]
    #[pyo3(signature = (root, game_id, control_plane, prepared=None))]
    fn new(
        py: Python<'_>,
        root: PathBuf,
        game_id: String,
        control_plane: PathBuf,
        prepared: Option<Vec<u8>>,
    ) -> PyResult<Self> {
        py.detach(move || {
            let game = NativePriorityGame::open_with(&root, &game_id, |record| {
                let rules: Box<dyn NativePriorityRules + Send> = if let Some(bytes) = prepared {
                    Box::new(PreparedPassRules::load(record, &bytes)?)
                } else {
                    Box::new(QuietRules::load(record)?)
                };
                Ok(rules)
            })
            .map_err(runtime_error)?;
            let auth = BrowserCommandAuth::open(&control_plane, None).map_err(runtime_error)?;
            Ok(Self {
                inner: Mutex::new(Some(OwnedMatch {
                    game_id,
                    game,
                    auth,
                    views: ResidentBrowserView::default(),
                })),
            })
        })
    }

    /// Release the write lease after any command inside the owner finishes.
    fn close(&self, py: Python<'_>) -> PyResult<()> {
        py.detach(|| {
            self.inner.lock().map_err(runtime_error)?.take();
            Ok(())
        })
    }

    fn active_revision(&self, py: Python<'_>) -> PyResult<u64> {
        py.detach(|| {
            let owner = self.inner.lock().map_err(runtime_error)?;
            let owner = owner
                .as_ref()
                .filter(|owner| owner.game.is_active())
                .ok_or_else(|| runtime_error(ResidentMatchError::ClosedOrInactive))?;
            Ok(owner.game.revision())
        })
    }

    /// Expect the token extracted by the Python transport after CSRF checks.
    /// The command body and receipt cross the bridge; the match state stays here.
    fn command(
        &self,
        py: Python<'_>,
        token: String,
        body: Vec<u8>,
    ) -> PyResult<(u16, Py<PyBytes>)> {
        let result = py.detach(|| {
            let mut owner = self.inner.lock().map_err(|_| locked())?;
            let response = owner
                .as_mut()
                .ok_or_else(locked)?
                .submit(&token, &body, None)?;
            serde_json::to_vec(&response)
                .map_err(|_| ResidentMatchError::SerializationFailed.into_http_failure())
        });
        wire(py, result)
    }

    /// The transport authenticated a guest and seat before entering the owner.
    /// Verify that they still match at admission, then expose only the response
    /// and the durable revision needed for the control-plane index.
    fn browser_command(
        &self,
        py: Python<'_>,
        token: String,
        guest: String,
        seat: String,
        body: Vec<u8>,
    ) -> PyResult<(u16, Py<PyBytes>, Option<u64>)> {
        let result = py.detach(|| {
            let mut owner = self.inner.lock().map_err(|_| locked())?;
            let owner = owner.as_mut().ok_or_else(locked)?;
            let response = owner.submit(&token, &body, Some((&guest, &seat)))?;
            let revision = response.receipt.ok.then(|| owner.game.revision());
            let body = serde_json::to_vec(&response)
                .map_err(|_| ResidentMatchError::SerializationFailed.into_http_failure())?;
            Ok((body, revision))
        });
        let (result, revision) = match result {
            Ok((body, revision)) => (Ok(body), revision),
            Err(error) => (Err(error), None),
        };
        let (status, body) = wire(py, result)?;
        Ok((status, body, revision))
    }

    fn priority_view(&self, py: Python<'_>, token: String) -> PyResult<(u16, Py<PyBytes>)> {
        let result = py.detach(|| {
            self.inner
                .lock()
                .map_err(|_| locked())?
                .as_ref()
                .ok_or_else(locked)?
                .priority_view(&token)
        });
        wire(py, result)
    }

    #[pyo3(signature = (token, guest, seat, cursor_key, full))]
    fn browser_observe(
        &self,
        py: Python<'_>,
        token: String,
        guest: String,
        seat: Option<String>,
        cursor_key: String,
        full: bool,
    ) -> PyResult<(u16, Py<PyBytes>)> {
        let result = py.detach(|| {
            let mut owner = self.inner.lock().map_err(|_| locked())?;
            owner.as_mut().ok_or_else(locked)?.observe(
                &token,
                &guest,
                seat.as_deref(),
                &cursor_key,
                full,
            )
        });
        wire(py, result)
    }

    fn drop_cursor(&self, py: Python<'_>, cursor_key: String) -> PyResult<()> {
        py.detach(|| {
            if let Some(owner) = self.inner.lock().map_err(runtime_error)?.as_mut() {
                owner.views.drop_cursor(&cursor_key);
            }
            Ok(())
        })
    }
}

impl OwnedMatch {
    fn observe(
        &mut self,
        token: &str,
        guest: &str,
        seat: Option<&str>,
        cursor: &str,
        full: bool,
    ) -> Result<Vec<u8>, HttpFailure> {
        let same_identity = if let Some(seat) = seat {
            let current = self.auth.authenticate_token(&self.game_id, token)?;
            current.guest_id() == guest && current.seat() == seat
        } else {
            self.auth.authenticate_guest_token(token)? == guest
        };
        if !same_identity {
            return Err(ResidentMatchError::MembershipChangedProjection.into_http_failure());
        }
        let packet = self
            .views
            .observe(&self.game, seat, cursor, full)
            .map_err(|_| ResidentMatchError::Unavailable.into_http_failure())?;
        serde_json::to_vec(&packet)
            .map_err(|_| ResidentMatchError::SerializationFailed.into_http_failure())
    }

    fn submit(
        &mut self,
        token: &str,
        body: &[u8],
        expected: Option<(&str, &str)>,
    ) -> Result<CommandResponse, HttpFailure> {
        let identity = self.auth.authenticate_token(&self.game_id, token)?;
        if expected
            .is_some_and(|(guest, seat)| identity.guest_id() != guest || identity.seat() != seat)
        {
            return Err(ResidentMatchError::MembershipChangedCommand.into_http_failure());
        }
        submit_command(&mut self.game, &self.game_id, &identity, body)
    }

    fn priority_view(&self, token: &str) -> Result<Vec<u8>, HttpFailure> {
        let identity = self.auth.authenticate_token(&self.game_id, token)?;
        let decision = self.game.priority_grant(identity.principal()).map(|grant| {
            json!({
                "decision_id":grant.decision_id, "actor":grant.actor, "capability":grant.token,
                "legal_action_ids":grant.legal_action_ids,
            })
        });
        serde_json::to_vec(&json!({"state_revision":self.game.revision(),"decision":decision}))
            .map_err(|_| ResidentMatchError::SerializationFailed.into_http_failure())
    }
}

fn wire(py: Python<'_>, result: Result<Vec<u8>, HttpFailure>) -> PyResult<(u16, Py<PyBytes>)> {
    let (status, response) = match result {
        Ok(body) => (200, body),
        Err(error) => (
            error.status,
            serde_json::to_vec(&json!({"detail":error.detail})).map_err(runtime_error)?,
        ),
    };
    Ok((status, PyBytes::new(py, &response).unbind()))
}

fn locked() -> HttpFailure {
    ResidentMatchError::LockPoisoned.into_http_failure()
}

fn runtime_error(error: impl std::fmt::Display) -> PyErr {
    PyRuntimeError::new_err(error.to_string())
}

#[pymodule]
fn _null_priority_resident(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<prepared_lobby::PreparedLobbyRules>()?;
    module.add_class::<prepared_lobby::PreparedActivationSources>()?;
    module.add_class::<ResidentMatch>()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resident_match_errors_map_to_expected_http_statuses() {
        assert_eq!(ResidentMatchError::ClosedOrInactive.status_code(), 503);
        assert_eq!(ResidentMatchError::Unavailable.status_code(), 503);
        assert_eq!(ResidentMatchError::LockPoisoned.status_code(), 503);
        assert_eq!(ResidentMatchError::SerializationFailed.status_code(), 503);
        assert_eq!(
            ResidentMatchError::MembershipChangedCommand.status_code(),
            403
        );
        assert_eq!(
            ResidentMatchError::MembershipChangedProjection.status_code(),
            403
        );

        let failure = ResidentMatchError::MembershipChangedCommand.into_http_failure();
        assert_eq!(failure.status, 403);
        assert!(failure.detail.contains("command admission"));
        assert_eq!(locked().status, 503);
    }
}
