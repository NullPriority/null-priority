//! Authenticate browser commands against the existing control-plane store.

use crate::checkpoint_io::{pilot_principal, sha256_hex};
use crate::http::http_failure;
use crate::{
    CommandEnvelope, CommandReceipt, GameCommandAuthority, HttpFailure, serve_command_request,
};
use chrono::{DateTime, Utc};
use rusqlite::{Connection, OpenFlags, OptionalExtension, Transaction};
use std::{
    io,
    path::Path,
    time::{Duration, SystemTime},
};
use subtle::ConstantTimeEq;
use tiny_http::{Header, Request};

mod queries {
    include!("browser_auth_queries.rs");
}

pub struct BrowserCommandAuth {
    store: Connection,
    guest_cookie: String,
    csrf_cookie: String,
}

/// The guest and seat are established from transport credentials and SQLite.
/// The private fields prevent an envelope from constructing this identity.
pub struct BrowserCommandIdentity {
    guest_id: String,
    seat: String,
    principal: String,
}

impl BrowserCommandIdentity {
    pub fn guest_id(&self) -> &str {
        &self.guest_id
    }
    pub fn seat(&self) -> &str {
        &self.seat
    }
    pub fn principal(&self) -> &str {
        &self.principal
    }
}

impl BrowserCommandAuth {
    /// Open an initialized Null Priority ServerStore without write permission.
    /// The namespace is the optional public port from MTG_COOKIE_NAMESPACE.
    pub fn open(path: &Path, namespace: Option<u16>) -> rusqlite::Result<Self> {
        let store = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        store.busy_timeout(Duration::from_secs(10))?;
        let suffix = namespace.map(|port| format!("_{port}")).unwrap_or_default();
        Ok(Self {
            store,
            guest_cookie: format!("commander_guest{suffix}"),
            csrf_cookie: format!("commander_csrf{suffix}"),
        })
    }

    fn credential(&self, request: &Request) -> Result<String, HttpFailure> {
        extract_credential(request.headers(), &self.guest_cookie, &self.csrf_cookie)
    }

    /// Authenticate the session token that a transport has already extracted
    /// after its own request and CSRF checks.
    pub fn authenticate_token(
        &self,
        game_id: &str,
        token: &str,
    ) -> Result<BrowserCommandIdentity, HttpFailure> {
        let credential = hash_nonempty_token(token)?;
        self.authorize(game_id, &credential)
    }

    /// Recheck a transport-authenticated credential for a public projection.
    /// The transport still checks membership, visibility, and spectator delay.
    pub fn authenticate_guest_token(&self, token: &str) -> Result<String, HttpFailure> {
        let credential = hash_nonempty_token(token)?;
        self.with_snapshot(|snapshot| session_guest(snapshot, &credential))
    }

    fn with_snapshot<T>(
        &self,
        f: impl FnOnce(&Transaction<'_>) -> Result<T, HttpFailure>,
    ) -> Result<T, HttpFailure> {
        let snapshot = self
            .store
            .unchecked_transaction()
            .map_err(store_unavailable)?;
        let value = f(&snapshot)?;
        snapshot.commit().map_err(store_unavailable)?;
        Ok(value)
    }

    fn authorize(
        &self,
        game_id: &str,
        credential: &str,
    ) -> Result<BrowserCommandIdentity, HttpFailure> {
        if game_id.is_empty() {
            return Err(http_failure(403, "Guest cannot access this game"));
        }
        self.with_snapshot(|snapshot| {
            let guest_id = session_guest(snapshot, credential)?;
            let seat: String = snapshot
                .prepare_cached(queries::GAME_SEAT)
                .map_err(store_unavailable)?
                .query_row([game_id, &guest_id], |row| row.get("seat"))
                .optional()
                .map_err(store_unavailable)?
                .filter(|seat: &String| !seat.is_empty())
                .ok_or_else(|| http_failure(403, "Guest cannot access this game"))?;
            Ok(BrowserCommandIdentity {
                guest_id,
                principal: pilot_principal(&seat),
                seat,
            })
        })
    }
}

fn header_values<'a>(headers: &'a [Header], name: &str) -> Vec<&'a str> {
    headers
        .iter()
        .filter(|header| header.field.as_str().as_str().eq_ignore_ascii_case(name))
        .map(|header| header.value.as_str())
        .collect()
}

fn is_valid_tab_id(tab: &str) -> bool {
    tab.len() == 32 && tab.bytes().all(|byte| byte.is_ascii_hexdigit())
}

fn hash_nonempty_token(token: &str) -> Result<String, HttpFailure> {
    if token.is_empty() {
        return Err(http_failure(401, "Missing guest session"));
    }
    Ok(sha256_hex(token.as_bytes()))
}

fn extract_credential(
    headers: &[Header],
    guest_cookie: &str,
    csrf_cookie: &str,
) -> Result<String, HttpFailure> {
    let auth_headers = header_values(headers, "Authorization");
    if auth_headers
        .first()
        .is_some_and(|value| value.starts_with("Bearer "))
    {
        if auth_headers.len() != 1 {
            return Err(http_failure(401, "Missing guest session"));
        }
        let token = auth_headers[0].strip_prefix("Bearer ").unwrap_or_default();
        return hash_nonempty_token(token);
    }
    let cookie_headers = header_values(headers, "Cookie");
    let cookies = cookie_headers.join("; ");
    let csrf_cookie_value = cookie(&cookies, csrf_cookie);
    let csrf_headers = header_values(headers, "X-CSRF-Token");
    let csrf_ok = csrf_headers.len() == 1
        && matches!(
            (csrf_cookie_value.as_deref(), csrf_headers.first().copied()),
            (Some(expected), Some(actual))
                if !expected.is_empty()
                    && expected.is_ascii()
                    && actual.is_ascii()
                    && bool::from(expected.as_bytes().ct_eq(actual.as_bytes()))
        );
    if !csrf_ok {
        return Err(http_failure(403, "CSRF token mismatch"));
    }
    if !auth_headers.is_empty() {
        return Err(http_failure(401, "Missing guest session"));
    }
    let tab_headers = header_values(headers, "X-Commander-Tab");
    if !tab_headers.is_empty() {
        if tab_headers.len() != 1 || !is_valid_tab_id(tab_headers[0]) {
            return Err(http_failure(400, "Invalid browser tab"));
        }
        let tab_cookie = format!("{guest_cookie}_tab_{}", tab_headers[0].to_ascii_lowercase());
        let token = cookie(&cookies, &tab_cookie).unwrap_or_default();
        return hash_nonempty_token(&token);
    }
    let token = cookie(&cookies, guest_cookie).unwrap_or_default();
    hash_nonempty_token(&token)
}

fn session_guest(snapshot: &Transaction<'_>, credential: &str) -> Result<String, HttpFailure> {
    let session = |sql| {
        snapshot
            .prepare_cached(sql)?
            .query_row([credential], |row| {
                Ok((
                    row.get::<_, String>("guest_id")?,
                    row.get::<_, String>("expires_at")?,
                    row.get::<_, Option<String>>("revoked_at")?,
                ))
            })
            .optional()
    };
    let session = match session(queries::PRIMARY_SESSION).map_err(store_unavailable)? {
        Some(session) => Some(session),
        None => session(queries::EXTRA_SESSION).map_err(store_unavailable)?,
    };
    let Some((guest_id, expiry, None)) = session else {
        return Err(http_failure(401, "Invalid guest session"));
    };
    if guest_id.is_empty() {
        return Err(http_failure(401, "Invalid guest session"));
    }
    let expiry = DateTime::parse_from_rfc3339(&expiry)
        .map_err(|_| http_failure(503, "Guest session store is unavailable"))?;
    if expiry <= DateTime::<Utc>::from(SystemTime::now()) {
        return Err(http_failure(401, "Guest session expired"));
    }
    Ok(guest_id)
}

/// Serve the normal browser command route using its real session store. Call
/// this while holding the serialized game owner so the second identity check
/// is adjacent to the durable command execution.
pub fn serve_browser_command_request<A>(
    request: Request,
    owner: &mut A,
    auth: &BrowserCommandAuth,
) -> io::Result<()>
where
    A: GameCommandAuthority<AuthenticatedRequest = BrowserCommandIdentity>,
{
    serve_command_request(request, &mut BrowserRoute { owner, auth }, |request| {
        auth.credential(request)
    })
}

struct BrowserRoute<'a, A> {
    owner: &'a mut A,
    auth: &'a BrowserCommandAuth,
}

struct BrowserAdmission<T> {
    inner: T,
    game_id: String,
    credential: String,
    identity: BrowserCommandIdentity,
}

impl<A: GameCommandAuthority<AuthenticatedRequest = BrowserCommandIdentity>> GameCommandAuthority
    for BrowserRoute<'_, A>
{
    type AuthenticatedRequest = String;
    type Admission = BrowserAdmission<A::Admission>;

    fn admit(
        &mut self,
        game_id: &str,
        credential: &String,
    ) -> Result<Self::Admission, HttpFailure> {
        let identity = self.auth.authorize(game_id, credential)?;
        let inner = self.owner.admit(game_id, &identity)?;
        Ok(BrowserAdmission {
            inner,
            game_id: game_id.into(),
            credential: credential.clone(),
            identity,
        })
    }

    fn submit_durable(
        &mut self,
        admission: Self::Admission,
        envelope: CommandEnvelope,
    ) -> Result<CommandReceipt, HttpFailure> {
        let current = self
            .auth
            .authorize(&admission.game_id, &admission.credential)
            .map_err(|error| {
                if error.status == 401 {
                    http_failure(403, error.detail)
                } else {
                    error
                }
            })?;
        if current.guest_id != admission.identity.guest_id {
            return Err(http_failure(403, "The guest session is no longer available"));
        }
        if current.seat != admission.identity.seat {
            return Err(http_failure(403, "The game seat changed"));
        }
        self.owner.submit_durable(admission.inner, envelope)
    }
}

fn cookie(header: &str, name: &str) -> Option<String> {
    let value = header
        .split(';')
        .filter_map(|chunk| chunk.split_once('='))
        .filter(|(key, _)| key.trim() == name)
        .map(|(_, value)| value.trim())
        .next_back()?;
    let Some(quoted) = value
        .strip_prefix('"')
        .and_then(|value| value.strip_suffix('"'))
    else {
        return Some(value.to_owned());
    };
    let mut decoded = String::with_capacity(quoted.len());
    let mut chars = quoted.chars();
    while let Some(ch) = chars.next() {
        if ch == '\\'
            && let Some(escaped) = chars.next()
        {
            let mut tail = chars.clone();
            let digits = (
                escaped.to_digit(8),
                tail.next().and_then(|c| c.to_digit(8)),
                tail.next().and_then(|c| c.to_digit(8)),
            );
            if let (Some(first @ 0..=3), Some(second), Some(third)) = digits {
                decoded.push(
                    char::from_u32(first * 64 + second * 8 + third).expect("byte is valid Unicode"),
                );
                chars = tail;
            } else {
                decoded.push(escaped);
            }
        } else {
            decoded.push(ch);
        }
    }
    Some(decoded)
}

fn store_unavailable(_: rusqlite::Error) -> HttpFailure {
    http_failure(503, "Guest session store is unavailable")
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::TimeDelta;

    fn header(name: &str, value: &str) -> Header {
        Header::from_bytes(name.as_bytes(), value.as_bytes()).unwrap()
    }

    fn seed_store() -> (tempfile::TempDir, std::path::PathBuf) {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("store.sqlite3");
        let conn = Connection::open(&path).unwrap();
        conn.execute_batch(
            "CREATE TABLE guest_sessions (
                guest_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                token_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                revoked_at TEXT
            );
            CREATE TABLE guest_discord_identities (
                discord_id TEXT PRIMARY KEY,
                guest_id TEXT NOT NULL
            );
            CREATE TABLE guest_extra_sessions (
                token_hash TEXT PRIMARY KEY,
                guest_id TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE games (
                game_id TEXT PRIMARY KEY,
                room_id TEXT NOT NULL
            );
            CREATE TABLE room_seats (
                room_id TEXT NOT NULL,
                guest_id TEXT NOT NULL,
                seat TEXT NOT NULL
            );",
        )
        .unwrap();
        let future = (DateTime::<Utc>::from(SystemTime::now()) + TimeDelta::hours(1)).to_rfc3339();
        let past = (DateTime::<Utc>::from(SystemTime::now()) - TimeDelta::hours(1)).to_rfc3339();
        let alice_hash = sha256_hex(b"tok-alice");
        let bob_primary_hash = sha256_hex(b"tok-bob-primary");
        let bob_extra_hash = sha256_hex(b"tok-bob-extra");
        let exp_hash = sha256_hex(b"tok-exp");
        let rev_hash = sha256_hex(b"tok-rev");
        let spec_hash = sha256_hex(b"tok-spec");
        conn.execute(
            "INSERT INTO guest_sessions VALUES (?1, 'Alice', ?2, ?3, NULL)",
            ["g-alice", alice_hash.as_str(), future.as_str()],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO guest_sessions VALUES (?1, 'Bob', ?2, ?3, NULL)",
            ["g-bob", bob_primary_hash.as_str(), future.as_str()],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO guest_discord_identities VALUES ('d-1', 'g-bob')",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO guest_extra_sessions VALUES (?1, 'g-bob', ?2)",
            [bob_extra_hash.as_str(), future.as_str()],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO guest_sessions VALUES (?1, 'Exp', ?2, ?3, NULL)",
            ["g-exp", exp_hash.as_str(), past.as_str()],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO guest_sessions VALUES (?1, 'Rev', ?2, ?3, ?4)",
            ["g-rev", rev_hash.as_str(), future.as_str(), past.as_str()],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO guest_sessions VALUES (?1, 'Spec', ?2, ?3, NULL)",
            ["g-spec", spec_hash.as_str(), future.as_str()],
        )
        .unwrap();
        conn.execute("INSERT INTO games VALUES ('game-1', 'room-1')", [])
            .unwrap();
        conn.execute("INSERT INTO games VALUES ('game-2', 'room-2')", [])
            .unwrap();
        conn.execute(
            "INSERT INTO room_seats VALUES ('room-1', 'g-alice', 'A')",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO room_seats VALUES ('room-1', 'g-bob', 'B')",
            [],
        )
        .unwrap();
        drop(conn);
        (dir, path)
    }

    struct DummyOwner {
        commits: usize,
    }

    impl GameCommandAuthority for DummyOwner {
        type AuthenticatedRequest = BrowserCommandIdentity;
        type Admission = String;

        fn admit(
            &mut self,
            _game_id: &str,
            identity: &BrowserCommandIdentity,
        ) -> Result<Self::Admission, HttpFailure> {
            Ok(identity.seat().to_owned())
        }

        fn submit_durable(
            &mut self,
            _admission: Self::Admission,
            envelope: CommandEnvelope,
        ) -> Result<CommandReceipt, HttpFailure> {
            self.commits += 1;
            Ok(CommandReceipt {
                ok: true,
                code: "accepted".into(),
                summary: "ok".into(),
                game_id: envelope.game_id,
                command_id: envelope.command_id,
                decision_id: Some(envelope.decision_id),
                state_revision: 1,
                state_changed: true,
                event_ids: Vec::new(),
                replayed: false,
            })
        }
    }

    #[test]
    fn credential_extraction_prevents_tab_csrf_and_auth_fallbacks() {
        let g = "commander_guest_4888";
        let c = "commander_csrf_4888";
        let tab = "0123456789abcdef0123456789abcdef";

        // Valid tab cookie wins over legacy cookie.
        let creds = extract_credential(
            &[
                header("X-Commander-Tab", &tab.to_ascii_uppercase()),
                header("X-CSRF-Token", "csrf1"),
                header(
                    "Cookie",
                    &format!("{c}=csrf1; {g}=legacy; {g}_tab_{tab}=\"tabtok\""),
                ),
            ],
            g,
            c,
        )
        .unwrap();
        assert_eq!(creds, sha256_hex(b"tabtok"));

        // Invalid or duplicate X-Commander-Tab rejects with 400 instead of falling back.
        let err = extract_credential(
            &[
                header("X-Commander-Tab", "not-a-tab"),
                header("X-CSRF-Token", "csrf1"),
                header("Cookie", &format!("{c}=csrf1; {g}=legacy")),
            ],
            g,
            c,
        )
        .unwrap_err();
        assert_eq!(err.status, 400);

        let err = extract_credential(
            &[
                header("X-Commander-Tab", tab),
                header("X-Commander-Tab", tab),
                header("X-CSRF-Token", "csrf1"),
                header("Cookie", &format!("{c}=csrf1; {g}_tab_{tab}=tabtok")),
            ],
            g,
            c,
        )
        .unwrap_err();
        assert_eq!(err.status, 400);

        // Missing tab cookie does NOT fall back to legacy cookie.
        let err = extract_credential(
            &[
                header("X-Commander-Tab", tab),
                header("X-CSRF-Token", "csrf1"),
                header("Cookie", &format!("{c}=csrf1; {g}=legacy")),
            ],
            g,
            c,
        )
        .unwrap_err();
        assert_eq!(err.status, 401);

        // Duplicate or malformed Authorization never falls back to cookies.
        let err = extract_credential(
            &[
                header("Authorization", "Bearer a"),
                header("Authorization", "Bearer b"),
                header("X-CSRF-Token", "csrf1"),
                header("Cookie", &format!("{c}=csrf1; {g}=legacy")),
            ],
            g,
            c,
        )
        .unwrap_err();
        assert_eq!(err.status, 401);

        let err = extract_credential(
            &[
                header("Authorization", "Basic abc"),
                header("X-CSRF-Token", "csrf1"),
                header("Cookie", &format!("{c}=csrf1; {g}=legacy")),
            ],
            g,
            c,
        )
        .unwrap_err();
        assert_eq!(err.status, 401);

        // Duplicate or non-ASCII CSRF rejects with 403.
        let err = extract_credential(
            &[
                header("X-CSRF-Token", "csrf1"),
                header("X-CSRF-Token", "csrf1"),
                header("Cookie", &format!("{c}=csrf1; {g}=legacy")),
            ],
            g,
            c,
        )
        .unwrap_err();
        assert_eq!(err.status, 403);
    }

    #[test]
    fn sqlite_auth_enforces_session_validity_and_seat_isolation() {
        let (_dir, path) = seed_store();
        let auth = BrowserCommandAuth::open(&path, Some(4888)).unwrap();

        let alice = auth.authenticate_token("game-1", "tok-alice").unwrap();
        assert_eq!(alice.principal(), "pilot:A");

        // Linked discord guest rejects primary session, accepts extra session.
        assert_eq!(
            auth.authenticate_token("game-1", "tok-bob-primary")
                .err()
                .unwrap()
                .status,
            401
        );
        let bob = auth.authenticate_token("game-1", "tok-bob-extra").unwrap();
        assert_eq!(bob.principal(), "pilot:B");

        // Seat isolation across games and spectator exclusion.
        assert_eq!(
            auth.authenticate_token("game-2", "tok-alice")
                .err()
                .unwrap()
                .status,
            403
        );
        assert_eq!(
            auth.authenticate_token("game-1", "tok-spec")
                .err()
                .unwrap()
                .status,
            403
        );
        assert_eq!(
            auth.authenticate_token("game-1", "tok-exp")
                .err()
                .unwrap()
                .status,
            401
        );
        assert_eq!(
            auth.authenticate_token("game-1", "tok-rev")
                .err()
                .unwrap()
                .status,
            401
        );
    }

    #[test]
    fn browser_route_rechecks_seat_and_revocation_before_commit() {
        let (_dir, path) = seed_store();
        let auth = BrowserCommandAuth::open(&path, Some(4888)).unwrap();
        let mut owner = DummyOwner { commits: 0 };
        let envelope = || {
            CommandEnvelope::decode(
                br#"{"protocol_version":"3.0","game_id":"game-1","command_id":"cmd-1","decision_id":"D1","action_id":"pass","capability":"c_tok","expected_view_revision":0,"choices":{}}"#,
            )
            .unwrap()
        };

        // Seat mutation between admit and submit_durable returns 403 and prevents commit.
        {
            let mut route = BrowserRoute {
                owner: &mut owner,
                auth: &auth,
            };
            let cred = sha256_hex(b"tok-alice");
            let admission = route.admit("game-1", &cred).unwrap();
            let rw = Connection::open(&path).unwrap();
            rw.execute(
                "UPDATE room_seats SET seat='Z' WHERE guest_id='g-alice'",
                [],
            )
            .unwrap();
            drop(rw);
            let err = route.submit_durable(admission, envelope()).unwrap_err();
            assert_eq!(err.status, 403);
            assert_eq!(err.detail, "The game seat changed");
        }
        assert_eq!(owner.commits, 0);

        // Revocation between admit and submit_durable remaps 401 -> 403 and prevents commit.
        {
            let mut route = BrowserRoute {
                owner: &mut owner,
                auth: &auth,
            };
            let cred = sha256_hex(b"tok-bob-extra");
            let admission = route.admit("game-1", &cred).unwrap();
            let rw = Connection::open(&path).unwrap();
            rw.execute(
                "UPDATE guest_sessions SET revoked_at='2026-01-01T00:00:00Z' WHERE guest_id='g-bob'",
                [],
            )
            .unwrap();
            drop(rw);
            let err = route.submit_durable(admission, envelope()).unwrap_err();
            assert_eq!(err.status, 403);
        }
        assert_eq!(owner.commits, 0);
    }

    #[test]
    fn cookie_decodes_quoted_octal_escapes_and_uses_last_value() {
        let header = r#"foo=first; foo="a\040b\"c""#;
        assert_eq!(cookie(header, "foo").as_deref(), Some("a b\"c"));
    }
}
