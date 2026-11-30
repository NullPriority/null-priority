from __future__ import annotations

"""Server-owned artwork generation through the OpenAI Images API."""

import base64
from dataclasses import dataclass, field
import http.client
import json
import socket
from threading import BoundedSemaphore, Event, Timer
from typing import Mapping, Protocol

from .deck_artwork import ARTWORK_TEXT_LIMIT
from .deck_artwork_media import MAX_ARTWORK_BYTES


_HOST = "api.openai.com"
_PATH = "/v1/images/generations"
_MODEL = "gpt-image-2"
_CONNECT_TIMEOUT = 10.0
_ATTEMPT_TIMEOUT = 120.0
_MAX_ENCODED_IMAGE = ((MAX_ARTWORK_BYTES + 2) // 3) * 4
_MAX_RESPONSE_BYTES = _MAX_ENCODED_IMAGE + 64 * 1024


class ArtworkGenerationError(RuntimeError):
    """The generation did not return one bounded image."""


@dataclass(frozen=True, slots=True)
class OpenAIArtworkSettings:
    api_key: str = field(repr=False)

    def __post_init__(self) -> None:
        if not (
            0 < len(self.api_key) <= 512 and self.api_key.isascii()
            and all(character.isprintable() and not character.isspace() for character in self.api_key)
        ):
            raise ValueError("Set a valid QUORUNE_ARTWORK_OPENAI_API_KEY before enabling OpenAI artwork.")

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> OpenAIArtworkSettings | None:
        mode = environment.get("QUORUNE_ARTWORK_PROVIDER", "").strip().casefold()
        if mode in {"", "off", "codex"}:
            return None
        if mode != "openai":
            raise ValueError("QUORUNE_ARTWORK_PROVIDER must be off, codex, or openai.")
        return cls(environment.get("QUORUNE_ARTWORK_OPENAI_API_KEY", "").strip())


class ImageTransport(Protocol):
    def __call__(self, api_key: str, body: bytes, *, timeout: float, limit: int) -> bytes: ...


def _https_image_transport(api_key: str, body: bytes, *, timeout: float, limit: int) -> bytes:
    """Send one fixed-origin TLS request and stop reading at the response or time limit."""
    if timeout <= 0:
        raise TimeoutError("Artwork generation timed out.")
    connection = http.client.HTTPSConnection(_HOST, timeout=min(_CONNECT_TIMEOUT, timeout))
    expired = Event()
    wire: socket.socket | None = None

    def interrupt() -> None:
        expired.set()
        if wire is not None:
            try:
                wire.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    timer = Timer(timeout, interrupt)
    timer.daemon = True
    timer.start()
    try:
        connection.connect()
        wire = connection.sock
        if expired.is_set() or wire is None:
            raise TimeoutError("Artwork generation timed out.")
        wire.settimeout(timeout)
        connection.request("POST", _PATH, body, {
            "Authorization": "Bearer " + api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "Connection": "close",
        })
        with connection.getresponse() as response:
            if response.status != 200:
                raise ArtworkGenerationError("The artwork provider did not complete the generation.")
            declared_length = response.getheader("Content-Length")
            if declared_length is not None and (not declared_length.isdecimal() or int(declared_length) > limit):
                raise ArtworkGenerationError("The artwork response exceeds the supported size.")
            output = bytearray()
            while not expired.is_set():
                part = response.read1(min(64 * 1024, limit + 1 - len(output)))
                if expired.is_set():
                    break
                if not part:
                    return bytes(output)
                output.extend(part)
                if len(output) > limit:
                    raise ArtworkGenerationError("The artwork response exceeds the supported size.")
        raise TimeoutError("Artwork generation timed out.")
    except (OSError, http.client.HTTPException) as exc:
        if expired.is_set() or isinstance(exc, TimeoutError):
            raise TimeoutError("Artwork generation timed out.") from None
        raise ArtworkGenerationError("The artwork provider could not be reached.") from None
    finally:
        timer.cancel()
        connection.close()


class OpenAIArtworkProvider:
    def __init__(self, settings: OpenAIArtworkSettings, *, transport: ImageTransport = _https_image_transport):
        self.settings = settings
        self.transport = transport
        self.slots = BoundedSemaphore(2)

    def generate(self, *, theme: str, subject: str) -> bytes:
        if (
            not isinstance(theme, str) or not isinstance(subject, str)
            or len(theme) > ARTWORK_TEXT_LIMIT or len(subject) > ARTWORK_TEXT_LIMIT or not theme.strip()
        ):
            raise ArtworkGenerationError("The artwork prompt is outside the supported limits.")
        prompt = (
            "Create an original illustration without lettering, logos, or card frames. "
            "Compose the important subjects near the center with room for a wide artwork crop.\n"
            f"Theme: {theme.strip()}"
        )
        if subject.strip():
            prompt += f"\nIllustration: {subject.strip()}"
        body = json.dumps({
            "model": _MODEL,
            "n": 1,
            "size": "1024x1024",
            "quality": "medium",
            "output_format": "png",
            "prompt": prompt,
        }, ensure_ascii=False).encode()

        if not self.slots.acquire(blocking=False):
            raise ArtworkGenerationError("Artwork generation is busy. Try again shortly.")
        try:
            response = self.transport(
                self.settings.api_key, body, timeout=_ATTEMPT_TIMEOUT, limit=_MAX_RESPONSE_BYTES,
            )
            return _decode_image(response)
        finally:
            self.slots.release()


def _decode_image(response: bytes) -> bytes:
    if len(response) > _MAX_RESPONSE_BYTES:
        raise ArtworkGenerationError("The artwork response exceeds the supported size.")
    try:
        results = json.loads(response)["data"]
        if not isinstance(results, list) or len(results) != 1:
            raise ValueError
        encoded = results[0]["b64_json"]
        if not isinstance(encoded, str) or len(encoded) > _MAX_ENCODED_IMAGE:
            raise ValueError
        image = base64.b64decode(encoded, validate=True)
    except (KeyError, RecursionError, TypeError, ValueError):
        raise ArtworkGenerationError("The artwork provider returned an invalid image response.") from None
    if not image or len(image) > MAX_ARTWORK_BYTES:
        raise ArtworkGenerationError("The returned image exceeds the supported size.")
    # The application route validates the PNG and strips metadata before storage.
    return image
