from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
import re
from typing import Callable

from fastapi import HTTPException, Request

from .permissions import require_live_permission
from .request_auth import _bearer, _runtime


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


def _codex_authorizer(
    request: Request, owner: str, pairing: CodexArtworkPairing | None,
) -> Callable[[], None]:
    store = _runtime(request).store
    token = _bearer(request) or ""

    def authorize() -> None:
        if pairing is not None:
            if not pairing.key:
                raise HTTPException(503, "Codex artwork is unavailable.")
            require_live_permission(store, owner, token, "deck.codex_artwork")

    authorize()
    return authorize
