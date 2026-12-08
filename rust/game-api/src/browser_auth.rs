//! Authenticate browser commands against the existing control-plane store.

use crate::{
    CommandEnvelope, CommandReceipt, GameCommandAuthority, HttpFailure, serve_command_request,
};
use chrono::{DateTime, Utc};
use ring::digest::{SHA256, digest};
use rusqlite::{Connection, OpenFlags, OptionalExtension, Transaction};
use std::{
    fmt::Write,
    io,
    path::Path,
    time::{Duration, SystemTime},
};
use subtle::ConstantTimeEq;
use tiny_http::Request;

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
        let header = |name| {
            request
                .headers()
                .iter()
                .find(|header| header.field.equiv(name))
                .map(|header| header.value.as_str())
        };
        let token = if let Some(token) =
            header("Authorization").and_then(|value| value.strip_prefix("Bearer "))
        {
            token.to_owned()
        } else {
            let cookies = header("Cookie").unwrap_or_default();
            let csrf_cookie = cookie(cookies, &self.csrf_cookie);
            let csrf_header = header("X-CSRF-Token");
            if !matches!((csrf_cookie, csrf_header), (Some(cookie), Some(header)) if
                !cookie.is_empty() && bool::from(cookie.as_bytes().ct_eq(header.as_bytes())))
            {
                return Err(failure(403, "CSRF token mismatch"));
            }
            let tab = header("X-Commander-Tab")
                .filter(|tab| tab.len() == 32 && tab.bytes().all(|byte| byte.is_ascii_hexdigit()));
            let tab_cookie =
                tab.map(|tab| format!("{}_tab_{}", self.guest_cookie, tab.to_ascii_lowercase()));
            cookie(cookies, tab_cookie.as_deref().unwrap_or(&self.guest_cookie)).unwrap_or_default()
        };
        if token.is_empty() {
            return Err(failure(401, "Missing guest session"));
        }
        Ok(credential_digest(&token))
    }

    /// Authenticate the session token that a transport has already extracted
    /// after its own request and CSRF checks.
    pub fn authenticate_token(
        &self,
        game_id: &str,
        token: &str,
    ) -> Result<BrowserCommandIdentity, HttpFailure> {
        if token.is_empty() {
            return Err(failure(401, "Missing guest session"));
        }
        self.authorize(game_id, &credential_digest(token))
    }

    /// Recheck a transport-authenticated credential for a public projection.
    /// The transport still checks membership, visibility, and spectator delay.
    pub fn authenticate_guest_token(&self, token: &str) -> Result<String, HttpFailure> {
        if token.is_empty() {
            return Err(failure(401, "Missing guest session"));
        }
        let snapshot = self
            .store
            .unchecked_transaction()
            .map_err(store_unavailable)?;
        let guest = session_guest(&snapshot, &credential_digest(token))?;
        snapshot.commit().map_err(store_unavailable)?;
        Ok(guest)
    }

    fn authorize(
        &self,
        game_id: &str,
        credential: &str,
    ) -> Result<BrowserCommandIdentity, HttpFailure> {
        let snapshot = self
            .store
            .unchecked_transaction()
            .map_err(store_unavailable)?;
        let guest_id = session_guest(&snapshot, credential)?;
        let seat: String = snapshot
            .prepare_cached(queries::GAME_SEAT)
            .map_err(store_unavailable)?
            .query_row([game_id, &guest_id], |row| row.get("seat"))
            .optional()
            .map_err(store_unavailable)?
            .ok_or_else(|| failure(403, "Guest cannot access this game"))?;
        snapshot.commit().map_err(store_unavailable)?;
        Ok(BrowserCommandIdentity {
            guest_id,
            principal: format!("pilot:{seat}"),
            seat,
        })
    }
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
        return Err(failure(401, "Invalid guest session"));
    };
    let expiry = DateTime::parse_from_rfc3339(&expiry)
        .map_err(|_| failure(503, "Guest session store is unavailable"))?;
    if expiry <= DateTime::<Utc>::from(SystemTime::now()) {
        return Err(failure(401, "Guest session expired"));
    }
    Ok(guest_id)
}

fn credential_digest(token: &str) -> String {
    let mut hash = String::with_capacity(64);
    for byte in digest(&SHA256, token.as_bytes()).as_ref() {
        write!(hash, "{byte:02x}").expect("writing to a string cannot fail");
    }
    hash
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
                    failure(403, &error.detail)
                } else {
                    error
                }
            })?;
        if current.guest_id != admission.identity.guest_id {
            return Err(failure(403, "The guest session is no longer available"));
        }
        if current.seat != admission.identity.seat {
            return Err(failure(403, "The game seat changed"));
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
    failure(503, "Guest session store is unavailable")
}

fn failure(status: u16, detail: &str) -> HttpFailure {
    HttpFailure {
        status,
        detail: detail.to_owned(),
    }
}
