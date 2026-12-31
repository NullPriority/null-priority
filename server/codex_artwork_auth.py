from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
import re
from typing import Callable

from fastapi import HTTPException, Request

from .permissions import bootstrap_admin, effective_permissions
from .request_auth import _bearer, _runtime
from .store import ServerStore, StoreForbidden, require_session


_PAIRING_CODE = r"[A-Za-z0-9_-]{32,128}"


@dataclass(frozen=True, slots=True)
class CodexArtworkPairing:
    key: bytes = field(repr=False)

    @classmethod
    def from_file(cls, path: Path) -> CodexArtworkPairing:
        try:
            if not path.is_file():
                raise ValueError
            with path.open("rb") as source:
                raw = source.read(131)
            code = raw.rstrip(b"\r\n").decode("ascii")
            if len(raw) > 130 or not re.fullmatch(_PAIRING_CODE, code):
                raise ValueError
        except (OSError, ValueError):
            raise ValueError("QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE must contain a valid pairing code.") from None
        return cls(sha256(code.encode("ascii")).digest())


def artwork_generation_allowed(
    store: ServerStore, owner: str, pairing: CodexArtworkPairing | None, *, token: str | None = None,
) -> bool:
    """A personal MCP connection never grants server-paid generation."""
    with store._connection() as connection:
        connection.execute("BEGIN")
        if token is not None:
            try:
                require_session(connection, owner, token)
            except StoreForbidden as exc:
                raise HTTPException(401, "The artwork session ended.") from exc
        if pairing is None and bootstrap_admin(connection, store, owner):
            return False
        return (pairing is None or bool(pairing.key)) and (
            "deck.codex_artwork" in effective_permissions(connection, store, owner)
        )


def _codex_authorizer(
    request: Request, owner: str, pairing: CodexArtworkPairing | None,
) -> Callable[[], None]:
    store = _runtime(request).store
    token = _bearer(request) or ""

    def authorize() -> None:
        if pairing is not None and not pairing.key:
            raise HTTPException(503, "Codex artwork is unavailable.")
        if not artwork_generation_allowed(store, owner, pairing, token=token):
            raise HTTPException(403, "Server artwork generation is unavailable for your account.")

    authorize()
    return authorize
