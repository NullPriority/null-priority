use crate::{
    CommandEnvelope, GAME_COMMAND_PATH, GameCommandAuthority, HttpFailure, invalid_envelope,
    submit_with_body,
};
use percent_encoding::percent_decode_str;
use serde::Serialize;
use std::io::{self, Read};
use tiny_http::{Header, Method, Request, Response, StatusCode};

const MAX_COMMAND_BODY_BYTES: usize = 1024 * 1024;

/// Serve a canonical game-command request on a Rust HTTP listener.
/// The caller provides the server's authentication and CSRF check. The game
/// owner is responsible for its serialized transaction and durable receipt.
pub fn serve_command_request<A: GameCommandAuthority>(
    mut request: Request,
    owner: &mut A,
    authenticate: impl FnOnce(&Request) -> Result<A::AuthenticatedRequest, HttpFailure>,
) -> io::Result<()> {
    let response = (|| {
        let path = request
            .url()
            .split_once('?')
            .map_or(request.url(), |(path, _)| path);
        let path = percent_decode_str(path).decode_utf8().ok();
        let game_id = path
            .as_deref()
            .and_then(game_path_id)
            .ok_or_else(|| http_failure(404, "Not Found"))?;
        if request.method() != &Method::Post {
            return Err(http_failure(405, "Method Not Allowed"));
        }
        let game_id = game_id.to_owned();
        let identity = authenticate(&request)?;
        submit_with_body(owner, &game_id, &identity, || {
            let body = read_bounded(request.as_reader(), MAX_COMMAND_BODY_BYTES)?;
            CommandEnvelope::decode(&body).map_err(invalid_envelope)
        })
    })();
    match response {
        Ok(payload) => respond_json(request, 200, &payload),
        Err(error) => respond_error(request, &error),
    }
}

pub(crate) fn http_failure(status: u16, detail: impl Into<String>) -> HttpFailure {
    HttpFailure {
        status,
        detail: detail.into(),
    }
}

fn read_bounded(reader: impl Read, limit: usize) -> Result<Vec<u8>, HttpFailure> {
    let cap = u64::try_from(limit).unwrap_or(u64::MAX).saturating_add(1);
    let mut body = Vec::new();
    reader
        .take(cap)
        .read_to_end(&mut body)
        .map_err(|_| http_failure(400, "Could not read command body"))?;
    if body.len() > limit {
        return Err(http_failure(413, "Command body is too large"));
    }
    Ok(body)
}

fn game_path_id(path: &str) -> Option<&str> {
    let (prefix, suffix) = GAME_COMMAND_PATH.split_once("{game_id}")?;
    let game_id = path.strip_prefix(prefix)?.strip_suffix(suffix)?;
    (!game_id.is_empty()
        && !matches!(game_id, "." | "..")
        && !game_id
            .chars()
            .any(|ch| ch.is_control() || matches!(ch, '/' | '\\')))
    .then_some(game_id)
}

fn respond_error(request: Request, error: &HttpFailure) -> io::Result<()> {
    #[derive(Serialize)]
    struct ErrorBody<'a> {
        detail: &'a str,
    }
    respond_json(
        request,
        error.status,
        &ErrorBody {
            detail: &error.detail,
        },
    )
}

fn static_header(name: &'static [u8], value: &'static [u8]) -> Header {
    Header::from_bytes(name, value).expect("static HTTP response header")
}

fn respond_json(request: Request, status: u16, payload: &impl Serialize) -> io::Result<()> {
    let json = serde_json::to_vec(payload).map_err(io::Error::other)?;
    let mut response = Response::from_data(json)
        .with_status_code(StatusCode(status))
        .with_header(static_header(b"Content-Type", b"application/json"))
        .with_header(static_header(b"Cache-Control", b"no-store"))
        .with_header(static_header(b"X-Content-Type-Options", b"nosniff"));
    if status == 405 {
        response = response.with_header(static_header(b"Allow", b"POST"));
    }
    request.respond(response)
}

#[cfg(test)]
mod tests {
    use super::*;

    struct FailingReader;

    impl Read for FailingReader {
        fn read(&mut self, _buf: &mut [u8]) -> io::Result<usize> {
            Err(io::Error::new(io::ErrorKind::BrokenPipe, "boom"))
        }
    }

    #[test]
    fn game_path_id_accepts_valid_and_rejects_traversal_or_control_chars() {
        assert_eq!(game_path_id("/api/v1/games/game-001/commands"), Some("game-001"));
        assert_eq!(game_path_id("/api/v1/games/g_1.2/commands"), Some("g_1.2"));
        for bad in [
            "/api/v1/games//commands",
            "/api/v1/games/./commands",
            "/api/v1/games/../commands",
            "/api/v1/games/a/b/commands",
            "/api/v1/games/a\\b/commands",
            "/api/v1/games/a\0b/commands",
            "/api/v1/games/a\nb/commands",
            "/api/v1/games/game-001/commands#frag",
            "/api/v1/games/game-001/other",
        ] {
            assert_eq!(game_path_id(bad), None, "{bad:?} must be rejected");
        }
    }

    #[test]
    fn read_bounded_enforces_size_limit_and_io_errors() {
        assert_eq!(read_bounded(&b"abc"[..], 3).unwrap(), b"abc");
        let too_large = read_bounded(&b"abcd"[..], 3).unwrap_err();
        assert_eq!(too_large.status, 413);
        let io_err = read_bounded(FailingReader, 16).unwrap_err();
        assert_eq!(io_err.status, 400);
    }
}
