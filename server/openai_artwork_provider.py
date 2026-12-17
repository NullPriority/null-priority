from __future__ import annotations

"""Server-owned artwork generation through the OpenAI Images API."""

import base64
from dataclasses import dataclass, field
import http.client
import json
import socket
from threading import BoundedSemaphore, Event, Thread, Timer
from typing import Mapping, Protocol

from .deck_artwork import ARTWORK_REFERENCE_LIMIT, ARTWORK_TEXT_LIMIT, ARTWORK_THEME_LENGTH_LIMIT, checked_theme_brief
from .artwork_studio_direction import ArtworkDirection
from .deck_artwork_direction import ARTWORK_REFERENCE_NOTES_LIMIT
from .deck_artwork_media import MAX_ARTWORK_BYTES, clean_artwork_png


_HOST = "api.openai.com"
_PATH = "/v1/images/generations"
_EDIT_PATH = "/v1/images/edits"
_MODEL = "gpt-image-2"
_CONNECT_TIMEOUT = 10.0
_ATTEMPT_TIMEOUT = 120.0
_MAX_ENCODED_IMAGE = ((MAX_ARTWORK_BYTES + 2) // 3) * 4
_MAX_RESPONSE_BYTES = _MAX_ENCODED_IMAGE + 64 * 1024


class ArtworkGenerationError(RuntimeError):
    """The generation did not return one bounded image."""


class ArtworkGenerationDeclined(ArtworkGenerationError):
    """The image provider explicitly declined the request."""


def illustration_prompt(*, theme: str, subject: str, reference: str = "", feedback: str | None = None) -> str:
    if (not isinstance(theme, str) or not isinstance(subject, str) or not isinstance(reference, str)
            or (feedback is None and not theme.strip()) or len(subject) > ARTWORK_TEXT_LIMIT
            or len(reference) > ARTWORK_REFERENCE_LIMIT):
        raise ArtworkGenerationError("The artwork prompt is outside the supported limits.")
    try:
        brief = checked_theme_brief(theme)
    except ValueError as exc:
        raise ArtworkGenerationError(str(exc)) from None
    direction = ArtworkDirection.from_brief(brief)
    art_notes = direction.for_pass("Illustration", "Style blend", "Composition", "Palette", "Lighting", "Surface")
    if feedback is None and direction.composition_guidance:
        art_notes = "\n".join(filter(None, (direction.composition_guidance, art_notes)))
    directions = {"theme": art_notes or "Keep a clear focal subject and quiet negative space.", "subject": subject.strip()}
    if reference.strip():
        directions["visual_reference"] = reference.strip()
    if feedback is not None:
        if (not isinstance(feedback, str) or not feedback.strip()
                or len(feedback.strip()) > ARTWORK_THEME_LENGTH_LIMIT):
            raise ArtworkGenerationError("The image feedback is outside the supported limits.")
        directions["feedback"] = feedback.strip()
        return (
            "Edit the supplied illustration using the feedback. Preserve its subjects, framing, and style "
            "where the feedback leaves them alone. Return one revised illustration without lettering, logos "
            "or card frames. The app renders the canonical card layout.\n"
            + json.dumps(directions, ensure_ascii=False)
        )
    return (
        "Art-direct one original illustration for this card face. Use the visual reference and theme brief "
        "to depict the subject according to the scene direction when specified. "
        "Honor any commander character mapping for that card. "
        "Center the important figures and effects with room for a card artwork crop. Use frame directions as palette "
        "and atmosphere. Return artwork without text, logos or a card frame. The app renders the layout.\n"
        + json.dumps(directions, ensure_ascii=False)
    )


def illustration_reference_prompt(*, theme: str, subject: str, reference: str, notes: str) -> str:
    if not isinstance(notes, str) or len(notes) > ARTWORK_REFERENCE_NOTES_LIMIT:
        raise ArtworkGenerationError("The reference notes are outside the supported limits.")
    return (
        "Use the attached PNG as visual inspiration within the requested scene direction. "
        "Apply the reference notes to the intended palette, motifs, or framing.\n"
        + illustration_prompt(theme=theme, subject=subject, reference=reference)
        + "\n" + json.dumps({"reference_notes": notes}, ensure_ascii=False)
    )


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


def _https_image_transport(
    api_key: str, body: bytes, *, timeout: float, limit: int, cancel: Event | None = None, editing: bool = False,
) -> bytes:
    """Send one bounded fixed-origin TLS request, allowing a caller to stop its local wait."""
    if cancel is not None and cancel.is_set():
        raise TimeoutError("Artwork generation was cancelled.")
    if timeout <= 0:
        raise TimeoutError("Artwork generation timed out.")
    connection = http.client.HTTPSConnection(_HOST, timeout=min(_CONNECT_TIMEOUT, timeout))
    expired = Event()
    finished = Event()
    wire: socket.socket | None = None

    def interrupt() -> None:
        expired.set()
        if wire is not None:
            try:
                wire.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def watch_cancellation(signal: Event) -> None:
        while not finished.wait(0.05):
            if signal.is_set():
                interrupt()
                return

    timer = Timer(timeout, interrupt)
    timer.daemon = True
    timer.start()
    if cancel is not None:
        Thread(target=watch_cancellation, args=(cancel,), daemon=True).start()
    try:
        connection.connect()
        wire = connection.sock
        if expired.is_set() or wire is None or (cancel is not None and cancel.is_set()):
            raise TimeoutError("Artwork generation timed out.")
        wire.settimeout(timeout)
        connection.request("POST", _EDIT_PATH if editing else _PATH, body, {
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
        finished.set()
        timer.cancel()
        connection.close()


class OpenAIArtworkProvider:
    def __init__(self, settings: OpenAIArtworkSettings, *, transport: ImageTransport = _https_image_transport):
        self.settings = settings
        self.transport = transport
        self.slots = BoundedSemaphore(2)

    def generate(self, *, theme: str, subject: str, reference: str = "") -> bytes:
        return self._generate(theme=theme, subject=subject, reference=reference, cancel=None)

    def generate_cancelable(self, *, theme: str, subject: str, cancel: Event, reference: str = "") -> bytes:
        return self._generate(theme=theme, subject=subject, reference=reference, cancel=cancel)

    def edit_illustration(self, *, image: bytes, feedback: str, theme: str, subject: str, reference: str = "") -> bytes:
        prompt = illustration_prompt(theme=theme, subject=subject, reference=reference, feedback=feedback)
        return self._image_edit(prompt, image, cancel=None)

    def generate_with_reference(
        self, *, theme: str, subject: str, reference_png: bytes, notes: str,
        cancel: Event, reference: str = "",
    ) -> bytes:
        if cancel.is_set():
            raise TimeoutError("Artwork generation was cancelled.")
        prompt = illustration_reference_prompt(theme=theme, subject=subject, reference=reference, notes=notes)
        png = self._image_edit(prompt, reference_png, cancel=cancel)
        if cancel.is_set():
            raise TimeoutError("Artwork generation was cancelled.")
        return png

    def _image_edit(self, prompt: str, image: bytes, *, cancel: Event | None) -> bytes:
        source = base64.b64encode(clean_artwork_png(image)).decode("ascii")
        body = json.dumps({
            "model": _MODEL, "n": 1, "size": "auto", "quality": "medium", "output_format": "png",
            "images": [{"image_url": "data:image/png;base64," + source}], "prompt": prompt,
        }, ensure_ascii=False).encode()
        return self._request_image(body, cancel=cancel, editing=True)

    def _generate(self, *, theme: str, subject: str, reference: str, cancel: Event | None) -> bytes:
        if cancel is not None and cancel.is_set():
            raise TimeoutError("Artwork generation was cancelled.")
        body = json.dumps({
            "model": _MODEL,
            "n": 1,
            "size": "1024x1024",
            "quality": "medium",
            "output_format": "png",
            "prompt": illustration_prompt(theme=theme, subject=subject, reference=reference),
        }, ensure_ascii=False).encode()
        return self._request_image(body, cancel=cancel)

    def _request_image(self, body: bytes, *, cancel: Event | None, editing: bool = False) -> bytes:
        if not self.slots.acquire(blocking=False):
            raise ArtworkGenerationError("Artwork generation is busy. Try again shortly.")
        try:
            if self.transport is _https_image_transport:
                response = _https_image_transport(
                    self.settings.api_key, body, timeout=_ATTEMPT_TIMEOUT, limit=_MAX_RESPONSE_BYTES,
                    cancel=cancel, editing=editing,
                )
            else:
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
