use crate::{
    CommandEnvelope, GAME_COMMAND_PATH, GameCommandAuthority, HttpFailure, invalid_envelope,
    submit_with_body,
};
use percent_encoding::percent_decode_str;
use serde::Serialize;
use std::io;
use tiny_http::{Header, Method, Request, Response, StatusCode};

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
        let path = percent_decode_str(path).decode_utf8_lossy();
        let game_id = game_path_id(&path).ok_or_else(|| HttpFailure {
            status: 404,
            detail: "Not Found".into(),
        })?;
        if request.method() != &Method::Post {
            return Err(HttpFailure {
                status: 405,
                detail: "Method Not Allowed".into(),
            });
        }
        let game_id = game_id.to_owned();
        let identity = authenticate(&request)?;
        submit_with_body(owner, &game_id, &identity, || {
            let mut body = Vec::new();
            request
                .as_reader()
                .read_to_end(&mut body)
                .map_err(|_| HttpFailure {
                    status: 400,
                    detail: "Could not read command body".into(),
                })?;
            CommandEnvelope::decode(&body).map_err(invalid_envelope)
        })
    })();
    match response {
        Ok(payload) => respond_json(request, 200, &payload),
        Err(error) => {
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
    }
}

fn game_path_id(path: &str) -> Option<&str> {
    let (prefix, suffix) = GAME_COMMAND_PATH.split_once("{game_id}")?;
    let game_id = path.strip_prefix(prefix)?.strip_suffix(suffix)?;
    (!game_id.is_empty() && !game_id.contains('/')).then_some(game_id)
}

fn respond_json(request: Request, status: u16, payload: &impl Serialize) -> io::Result<()> {
    let json = serde_json::to_vec(payload).map_err(io::Error::other)?;
    let content_type = Header::from_bytes(&b"Content-Type"[..], &b"application/json"[..])
        .expect("static JSON response header");
    let mut response = Response::from_data(json)
        .with_status_code(StatusCode(status))
        .with_header(content_type)
        .with_header(
            Header::from_bytes(&b"Cache-Control"[..], &b"no-store"[..])
                .expect("static cache policy"),
        );
    if status == 405 {
        let allow = Header::from_bytes(&b"Allow"[..], &b"POST"[..]).expect("static method header");
        response = response.with_header(allow);
    }
    request.respond(response)
}
