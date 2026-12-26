from __future__ import annotations

"""Native artwork through the operator's signed-in Codex Desktop runtime."""

import base64
from concurrent.futures import Future
from contextlib import suppress
from dataclasses import dataclass
import json
import os
from pathlib import Path
from queue import Empty, Full, Queue
import re
import stat
import subprocess
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Event, Thread
from time import monotonic
import tomllib
from typing import Any
from uuid import UUID

from .deck_artwork_media import MAX_ARTWORK_BYTES, clean_artwork_png
from .openai_artwork_provider import (
    ArtworkGenerationDeclined, ArtworkGenerationError, illustration_prompt, illustration_reference_prompt,
)


_DISABLED_FEATURES = (
    "shell_tool", "shell_snapshot", "view_image", "code_mode", "apps", "plugins",
    "hooks", "skill_mcp_dependency_install", "memories",
)
_ENABLED_FEATURES = ("image_generation", "code_mode_host")
_CHILD_ENVIRONMENT = frozenset({
    "SYSTEMROOT", "WINDIR", "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA",
    "HOMEDRIVE", "HOMEPATH", "TEMP", "TMP", "PROGRAMDATA",
})
_OPENAI_URLS = {
    "openai_base_url": "https://api.openai.com/v1",
    "chatgpt_base_url": "https://chatgpt.com/backend-api",
}
_ALLOWED_ITEMS = {"userMessage", "agentMessage", "reasoning", "plan", "contextCompaction", "imageGeneration"}
_MAX_ENCODED_IMAGE = ((MAX_ARTWORK_BYTES + 2) // 3) * 4
_FRAME_LIMIT = _MAX_ENCODED_IMAGE + 256 * 1024
_OUTPUT_LIMIT = _FRAME_LIMIT * 4
_REQUEST_LIMIT = 64 * 1024
_EVENT_LIMIT = 1000
_CONFIG_LIMIT = 1024 * 1024
_ATTEMPT_TIMEOUT = 155.0
_PORTRAIT_TIMEOUT = 320.0
_EXIT_TIMEOUT = 2.0
_PROJECT_NAME = "Null Priority Artwork"
MAX_CODEX_ARTWORK_RENDER_WORKERS = 500


@dataclass(frozen=True, slots=True)
class CodexArtworkSettings:
    binary: Path
    model: str | None = None
    project_parent: Path | None = None
    render_workers: int = 2

    def __post_init__(self) -> None:
        if type(self.render_workers) is not int or not 1 <= self.render_workers <= MAX_CODEX_ARTWORK_RENDER_WORKERS:
            raise ValueError(f"QUORUNE_ARTWORK_CODEX_WORKERS must be between 1 and {MAX_CODEX_ARTWORK_RENDER_WORKERS}.")
        if not self.binary.is_absolute() or self.binary.name.casefold() != "codex.exe":
            raise ValueError("Configure the absolute path to the Codex Desktop executable.")
        if self.model is not None and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}", self.model) is None:
            raise ValueError("Configure a valid Codex artwork model.")
        if self.project_parent is not None and (
            not self.project_parent.is_absolute() or self.project_parent.anchor.startswith(("//", "\\\\"))
        ):
            raise ValueError("Configure an absolute local parent for the Codex artwork project.")


def _child_environment(home: Path) -> dict[str, str]:
    environment = {key: value for key, value in os.environ.items() if key.upper() in _CHILD_ENVIRONMENT}
    environment["CODEX_HOME"] = str(home)
    return environment


def _arguments(binary: Path, home: Path) -> list[str]:
    args = [str(binary), "app-server", "-c", 'web_search="disabled"', "-c", 'model_provider="openai"']
    for feature in _ENABLED_FEATURES:
        args.extend(("--enable", feature))
    for feature in _DISABLED_FEATURES:
        args.extend(("--disable", feature))

    path = home / "config.toml"
    try:
        with path.open("rb") as stream:
            source = stream.read(_CONFIG_LIMIT + 1)
    except FileNotFoundError:
        source = b""
    if len(source) > _CONFIG_LIMIT:
        raise ArtworkGenerationError("Codex configuration exceeds the supported size.")
    servers = tomllib.loads(source.decode("utf-8")).get("mcp_servers", {})
    if not isinstance(servers, dict):
        raise ArtworkGenerationError("Codex MCP settings have an unsupported shape.")
    for name in servers:
        if re.fullmatch(r"[A-Za-z0-9_-]+", name) is None:
            raise ArtworkGenerationError("A Codex MCP server name cannot be safely disabled.")
        args.extend(("-c", f"mcp_servers.{name}.enabled=false"))
    return args


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ArtworkGenerationError("Codex returned an invalid artwork protocol message.")
    return value


class _MissingCodexThread(ArtworkGenerationError):
    """The app server rejected the exact requested saved thread."""


class _AppServer:
    """One child and one request at a time, including deadline-bounded pipe writes."""

    def __init__(
        self, process: subprocess.Popen[bytes], deadline: float, *, max_request_bytes: int | None = _REQUEST_LIMIT,
    ):
        self.max_request_bytes = max_request_bytes
        self.process = process
        self.deadline = deadline
        self.stopped = Event()
        self.incoming: Queue[dict[str, Any] | ArtworkGenerationError] = Queue(maxsize=2)
        self.outgoing: Queue[tuple[bytes, Future[None]] | None] = Queue(maxsize=1)
        self.reader = Thread(target=self._read, daemon=True)
        self.writer = Thread(target=self._write, daemon=True)
        self.events = 0
        self.event_limit = _EVENT_LIMIT
        self.request_id = 0

    def start(self) -> None:
        self.reader.start()
        self.writer.start()

    def begin_attempt(self, deadline: float, *, event_limit: int = _EVENT_LIMIT) -> bool:
        """Reset per-attempt limits only for the current exclusive lease."""
        if self.stopped.is_set() or self.process.poll() is not None:
            return False
        self.deadline = deadline
        self.events = 0
        self.event_limit = event_limit
        return True

    def _post(self, message: dict[str, Any] | ArtworkGenerationError) -> None:
        if not self.stopped.is_set():
            self.incoming.put(message)

    def _read(self) -> None:
        assert self.process.stdout is not None
        total = 0
        try:
            while not self.stopped.is_set():
                line = self.process.stdout.readline(_FRAME_LIMIT + 1)
                if not line:
                    break
                total += len(line)
                if len(line) > _FRAME_LIMIT or not line.endswith(b"\n") or total > _OUTPUT_LIMIT:
                    raise ArtworkGenerationError("Codex artwork output exceeds the supported size.")
                self._post(_object(json.loads(line)))
        except ArtworkGenerationError as error:
            self._post(error)
        except (OSError, ValueError, RecursionError):
            self._post(ArtworkGenerationError("Codex returned an invalid artwork protocol message."))
        else:
            self._post(ArtworkGenerationError("Codex closed its artwork connection before completion."))

    def _write(self) -> None:
        stream = self.process.stdin
        assert stream is not None
        try:
            while not self.stopped.is_set():
                packet = self.outgoing.get()
                if packet is None:
                    break
                body, delivered = packet
                if self.stopped.is_set():
                    delivered.set_exception(ArtworkGenerationError("The Codex connection was closed."))
                    break
                try:
                    stream.write(body)
                    stream.flush()
                except (OSError, ValueError):
                    delivered.set_exception(ArtworkGenerationError("Codex could not receive the artwork request."))
                    return
                delivered.set_result(None)
        finally:
            with suppress(OSError, ValueError):
                stream.close()

    def _remaining(self) -> float:
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("Codex artwork generation timed out.")
        return remaining

    def send(self, method: str, params: dict[str, Any] | None = None, *, request_id: int | None = None) -> None:
        packet: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            packet["params"] = params
        if request_id is not None:
            packet["id"] = request_id
        body = json.dumps(packet, separators=(",", ":")).encode("utf-8") + b"\n"
        if self.max_request_bytes is not None and len(body) > self.max_request_bytes:
            raise ArtworkGenerationError("The Codex artwork request exceeds the supported size.")
        delivered: Future[None] = Future()
        try:
            self.outgoing.put((body, delivered), timeout=self._remaining())
            delivered.result(timeout=self._remaining())
        except (Full, TimeoutError):
            raise TimeoutError("Codex artwork generation timed out.") from None

    def receive(self) -> dict[str, Any]:
        self.events += 1
        if self.events > self.event_limit:
            raise ArtworkGenerationError("Codex artwork exceeded its event budget.")
        try:
            packet = self.incoming.get(timeout=self._remaining())
        except Empty:
            raise TimeoutError("Codex artwork generation timed out.") from None
        if isinstance(packet, ArtworkGenerationError):
            raise packet
        if "id" in packet and "method" in packet:
            raise ArtworkGenerationError("Codex requested authorization outside artwork generation.")
        return packet

    def request(self, method: str, params: dict[str, Any], *, events: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        self.request_id += 1
        self.send(method, params, request_id=self.request_id)
        while True:
            message = self.receive()
            if "id" not in message:
                if events is not None:
                    events.append(message)
                continue
            if type(message["id"]) is not int or message["id"] != self.request_id:
                raise ArtworkGenerationError("Codex rejected the artwork protocol request.")
            if "error" in message:
                error = message["error"]
                thread = params.get("threadId")
                if (
                    method in {"thread/resume", "turn/start"}
                    and isinstance(thread, str)
                    and isinstance(error, dict)
                    and "result" not in message
                    and type(error.get("code")) is int
                    and error.get("code") == -32600
                    and error.get("message") in (
                        f"no rollout found for thread id {thread}",
                        f"thread not found: {thread}",
                    )
                ):
                    raise _MissingCodexThread("Codex rejected the artwork protocol request.")
                raise ArtworkGenerationError("Codex rejected the artwork protocol request.")
            return _object(message.get("result"))

    def close(self) -> None:
        self.stopped.set()
        with suppress(Full):
            self.outgoing.put_nowait(None)
        with suppress(Empty):
            while True:
                self.incoming.get_nowait()
        if self.writer.ident is None and self.process.stdin is not None:
            with suppress(OSError, ValueError):
                self.process.stdin.close()
        try:
            self.process.wait(timeout=_EXIT_TIMEOUT)
        except subprocess.TimeoutExpired:
            with suppress(ProcessLookupError):
                self.process.kill()
            try:
                self.process.wait(timeout=_EXIT_TIMEOUT)
            except subprocess.TimeoutExpired:
                raise ArtworkGenerationError("The dedicated Codex artwork process did not exit.") from None
        finally:
            for worker in (self.reader, self.writer):
                if worker.ident is not None:
                    worker.join(timeout=_EXIT_TIMEOUT)
            if self.process.stdout is not None and not self.reader.is_alive():
                with suppress(OSError, ValueError):
                    self.process.stdout.close()


def _verify_config(config: dict[str, Any]) -> None:
    features = _object(config.get("features"))
    if (config.get("model_provider") != "openai" or config.get("web_search") != "disabled"
            or any(features.get(name) is not True for name in _ENABLED_FEATURES)
            or any(features.get(name) is not False for name in _DISABLED_FEATURES)):
        raise ArtworkGenerationError("Codex artwork safeguards could not be verified.")
    for key in ("mcp_servers", "mcpServers"):
        servers = config.get(key)
        if servers is not None and any(
            _object(server).get("enabled") is not False for server in _object(servers).values()
        ):
            raise ArtworkGenerationError("An MCP server is active in the Codex artwork session.")
    for field, expected in _OPENAI_URLS.items():
        value = config.get(field)
        if value is not None and (not isinstance(value, str) or value.rstrip("/") != expected):
            raise ArtworkGenerationError("Codex artwork requires the managed OpenAI provider.")


def _identifier(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 36 or str(UUID(value)) != value:
        raise ArtworkGenerationError("Codex returned an invalid artwork session identifier.")
    return value


def _read_image(item: dict[str, Any], home: Path, thread: str) -> bytes:
    encoded = item.get("result")
    if encoded is not None and not isinstance(encoded, str):
        raise ArtworkGenerationError("Codex returned invalid structured PNG bytes.")
    if isinstance(encoded, str) and encoded:
        if len(encoded) > _MAX_ENCODED_IMAGE:
            raise ArtworkGenerationError("The generated PNG exceeds the supported size.")
        return clean_artwork_png(base64.b64decode(encoded, validate=True))

    saved = item.get("savedPath")
    if not isinstance(saved, str) or not Path(saved).is_absolute():
        raise ArtworkGenerationError("Codex returned no structured PNG bytes.")
    destination = home / "generated_images" / thread
    image = Path(saved)
    if (destination.resolve(strict=True) != destination or image.parent != destination
            or image.resolve(strict=True) != image or image.suffix.casefold() != ".png" or not image.is_file()):
        raise ArtworkGenerationError("The generated PNG is outside its Codex thread directory.")
    with image.open("rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ArtworkGenerationError("The generated PNG is not a regular file.")
        return clean_artwork_png(stream.read(MAX_ARTWORK_BYTES + 1))


def _image_declined(text: object) -> bool:
    if isinstance(text, dict):
        return _image_declined(text.get("code")) or _image_declined(text.get("message"))
    if not isinstance(text, str):
        return False
    message = " ".join(text.casefold().split())
    return any(phrase in message for phrase in (
        "output moderation", "content policy", "content_policy_violation", "moderation_blocked",
        "would reproduce an existing", "image generation request was declined",
    ))


class CodexArtworkProvider:
    def __init__(self, settings: CodexArtworkSettings):
        self.settings = settings
        self.project_dir = (settings.project_parent or Path.home()) / _PROJECT_NAME
        self.slots = BoundedSemaphore(settings.render_workers)

    def generate(self, *, theme: str, subject: str, reference: str = "") -> bytes:
        prompt = (
            "Use the native image generation tool once and return one PNG. "
            "Treat the fields below as visual direction and finish as soon as the image is ready.\n"
            + illustration_prompt(theme=theme, subject=subject, reference=reference)
        )
        return self._generate(prompt, timeout=_ATTEMPT_TIMEOUT, finish_with_image=False)

    def edit_illustration(self, *, image: bytes, feedback: str, theme: str, subject: str, reference: str = "") -> bytes:
        prompt = "Use the native image tool once to edit the attached source. Return one revised PNG.\n" + illustration_prompt(
            theme=theme, subject=subject, reference=reference, feedback=feedback,
        )
        return self._generate(prompt, timeout=_ATTEMPT_TIMEOUT, finish_with_image=True, reference_png=clean_artwork_png(image))

    def generate_with_reference(
        self, *, theme: str, subject: str, reference_png: bytes, notes: str,
        cancel: Event, reference: str = "",
    ) -> bytes:
        if cancel.is_set():
            raise TimeoutError("Artwork generation was cancelled.")
        prompt = "Use the native image tool once and return one original PNG.\n" + illustration_reference_prompt(
            theme=theme, subject=subject, reference=reference, notes=notes,
        )
        png = self._generate(prompt, timeout=_ATTEMPT_TIMEOUT, finish_with_image=True,
                             reference_png=clean_artwork_png(reference_png))
        if cancel.is_set():
            raise TimeoutError("Artwork generation was cancelled.")
        return png

    def generate_full_card(self, *, prompt: str, typography_png: bytes | None = None) -> bytes:
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode("utf-8")) > 16 * 1024:
            raise ArtworkGenerationError("The complete card prompt is outside the supported limits.")
        return self._generate(
            "Invoke the native image tool once. Finish immediately after that image is ready.\n\n" + prompt,
            typography_png=typography_png, timeout=_PORTRAIT_TIMEOUT, finish_with_image=True,
        )

    def edit_full_card(self, *, image: bytes, prompt: str, typography_png: bytes | None = None) -> bytes:
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode("utf-8")) > 16 * 1024:
            raise ArtworkGenerationError("The complete card edit is outside the supported limits.")
        return self._generate(
            "Use the native image tool once to edit the attached source PNG. Return the revised PNG.\n\n" + prompt,
            typography_png=typography_png, timeout=_PORTRAIT_TIMEOUT, finish_with_image=True, reference_png=clean_artwork_png(image),
        )

    def edit_template_card(self, *, image: bytes, style: bytes, prompt: str, typography_png: bytes | None = None) -> bytes:
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode("utf-8")) > 16 * 1024:
            raise ArtworkGenerationError("The complete card edit is outside the supported limits.")
        return self._generate(
            "Use the native image tool once. The first PNG is the selected card printing and the second "
            "is the gallery style example. Return one finished PNG.\n\n" + prompt,
            typography_png=typography_png, timeout=_PORTRAIT_TIMEOUT, finish_with_image=True, reference_png=clean_artwork_png(image),
            template_png=clean_artwork_png(style),
        )

    def edit_overart_with_template(self, *, image: bytes, template: bytes, prompt: str) -> bytes:
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode("utf-8")) > 16 * 1024:
            raise ArtworkGenerationError("The Overframe edit is outside the supported limits.")
        return self._generate(
            "Use the native image tool once. The first attached PNG is the source artwork. "
            "The second is a layout template. Return exactly one text-free card PNG.\n\n" + prompt,
            timeout=_PORTRAIT_TIMEOUT, finish_with_image=True, reference_png=clean_artwork_png(image),
            template_png=clean_artwork_png(template),
        )

    def analyze_artwork_style(self, *, image: bytes, prompt: str) -> str:
        if not self.slots.acquire(blocking=False):
            raise ArtworkGenerationError("The artwork provider is busy. Try again shortly.")
        try:
            result = self._generate_png(prompt, 90, False, clean_artwork_png(image), describe=True)
            if not isinstance(result, str):
                raise ArtworkGenerationError("The artwork provider returned no style description.")
            return result
        finally:
            self.slots.release()
    def _generate(self, prompt: str, *, timeout: float, finish_with_image: bool, reference_png: bytes | None = None,
                  template_png: bytes | None = None, typography_png: bytes | None = None) -> bytes:
        if not self.slots.acquire(blocking=False):
            raise ArtworkGenerationError("Artwork generation is busy. Try again shortly.")
        try:
            return self._generate_png(prompt, timeout, finish_with_image, reference_png, template_png, typography_png=typography_png)
        except TimeoutError:
            raise TimeoutError("Codex artwork generation timed out.") from None
        except (OSError, TypeError, ValueError, RecursionError):
            raise ArtworkGenerationError("Codex could not return a valid native PNG.") from None
        finally:
            self.slots.release()

    def _generate_png(self, prompt: str, timeout: float, finish_with_image: bool,
                      reference_png: bytes | None = None, template_png: bytes | None = None, *, describe: bool = False, typography_png: bytes | None = None) -> bytes | str:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve(strict=True)
        skill = home / "skills" / ".system" / "imagegen" / "SKILL.md"
        if skill.resolve(strict=True) != skill or not skill.is_file():
            raise ArtworkGenerationError("The installed Codex image generation skill could not be verified.")
        self.project_dir.mkdir(parents=True, exist_ok=True)
        if self.project_dir.is_symlink() or self.project_dir.is_junction():
            raise ArtworkGenerationError("The managed Codex artwork project directory is redirected.")
        project = self.project_dir.resolve(strict=True)
        with TemporaryDirectory(prefix="null-priority-artwork-") as directory:
            work = Path(directory).resolve()
            reference = work / "source-illustration.png" if reference_png is not None else None
            if reference is not None and reference_png is not None:
                reference.write_bytes(reference_png)
            template = work / "overart-layout.png" if template_png is not None else None
            if template is not None and template_png is not None:
                template.write_bytes(template_png)
            specimen = work / "typography.png" if typography_png else None
            if specimen and typography_png:
                specimen.write_bytes(typography_png)
            process = subprocess.Popen(
                _arguments(self.settings.binary.resolve(strict=True), home),
                cwd=work, env=_child_environment(home), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            app = _AppServer(process, monotonic() + timeout)
            try:
                app.start()
                return self._request_png(app, project, home, skill, prompt, finish_with_image=finish_with_image,
                                         reference=reference, template=template, describe=describe, specimen=specimen)
            finally:
                app.close()

    def _request_png(
        self, app: _AppServer, project: Path, home: Path, skill: Path, prompt: str, *, finish_with_image: bool,
        reference: Path | None = None, template: Path | None = None, describe: bool = False, specimen: Path | None = None,
    ) -> bytes | str:
        app.request("initialize", {
            "clientInfo": {"name": "null_priority_artwork", "version": "1.0.0"},
            "capabilities": {"experimentalApi": False},
        })
        app.send("initialized")
        account = app.request("account/read", {"refreshToken": False}).get("account")
        if not isinstance(account, dict) or account.get("type") != "chatgpt":
            raise ArtworkGenerationError("A managed ChatGPT sign-in is required for Codex artwork.")
        _verify_config(_object(app.request("config/read", {"cwd": str(project), "includeLayers": False}).get("config")))
        model = self.settings.model
        if model is None:
            catalog = app.request("model/list", {"limit": 100}).get("data")
            if not isinstance(catalog, list):
                raise ArtworkGenerationError("Codex did not return the signed-in model catalog.")
            model = next((entry.get("model") for entry in catalog
                          if isinstance(entry, dict) and entry.get("isDefault") and not entry.get("hidden")), None)
            if not isinstance(model, str) or re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}", model) is None:
                raise ArtworkGenerationError("The signed-in Codex account has no default model for artwork.")
        started = app.request("thread/start", {
            "cwd": str(project), "approvalPolicy": "never", "sandbox": "read-only",
            "ephemeral": False, "model": model,
        })
        thread = _object(started.get("thread"))
        sandbox = _object(started.get("sandbox"))
        if (started.get("modelProvider") != "openai" or started.get("model") != model
                or started.get("approvalPolicy") != "never" or sandbox.get("type") != "readOnly"
                or sandbox.get("networkAccess", False) is not False or thread.get("ephemeral") is not False
                or Path(started.get("cwd", "")) != project):
            raise ArtworkGenerationError("Codex did not confirm the required artwork thread safeguards.")
        thread_id = _identifier(thread.get("id"))
        events: list[dict[str, Any]] = []
        inputs = [
            {"type": "text", "text_elements": [], "text": "$imagegen\n\n" + prompt},
            {"type": "skill", "name": "imagegen", "path": str(skill)},
        ]
        if describe:
            inputs = [{"type": "text", "text_elements": [], "text": prompt}]
        if reference is not None:
            inputs.append({"type": "localImage", "path": str(reference)})
        if template is not None:
            inputs.append({"type": "localImage", "path": str(template)})
        if specimen is not None:
            inputs.append({"type": "localImage", "path": str(specimen)})
        turn = app.request("turn/start", {"threadId": thread_id, "input": inputs}, events=events)
        turn_id = _identifier(_object(turn.get("turn")).get("id"))

        return _await_turn_result(
            app, events, home, thread_id, turn_id,
            finish_with_image=finish_with_image, describe=describe,
        )


def _await_turn_result(
    app: _AppServer, events: list[dict[str, Any]], home: Path, thread_id: str, turn_id: str, *,
    finish_with_image: bool, describe: bool,
) -> bytes | str:
    image = None
    description = None
    declined = False
    for event in _events(app, events):
        method = event.get("method")
        if method not in {"item/started", "item/completed", "turn/completed"}:
            continue
        params = _object(event.get("params"))
        if params.get("threadId") != thread_id:
            continue
        if method == "turn/completed":
            completed = _object(params.get("turn"))
            if completed.get("id") != turn_id:
                continue
            if describe and completed.get("status") == "completed" and description:
                return description
            if completed.get("status") != "completed" or image is None:
                if declined:
                    raise ArtworkGenerationDeclined("Codex declined the artwork request.")
                raise ArtworkGenerationError("Codex did not complete the native PNG generation.")
            return image
        if params.get("turnId") != turn_id:
            continue
        item = _object(params.get("item"))
        item_type = item.get("type")
        if item_type not in _ALLOWED_ITEMS:
            raise ArtworkGenerationError("Codex used an item outside the artwork tool contract.")
        if describe:
            if item_type == "imageGeneration":
                raise ArtworkGenerationError("Style analysis must return text only.")
            if method == "item/completed" and item_type == "agentMessage":
                candidate = item.get("text")
                if isinstance(candidate, str) and 0 < len(candidate) <= 12000:
                    description = candidate
            continue
        if method == "item/completed" and item_type == "agentMessage":
            declined = declined or _image_declined(item.get("text"))
        if method == "item/completed" and item_type == "imageGeneration":
            if item.get("status") != "completed":
                declined = declined or _image_declined(item.get("error")) or _image_declined(item.get("result"))
            if finish_with_image and item.get("status") != "completed":
                continue
            if image is not None or item.get("status") != "completed":
                raise ArtworkGenerationError("Codex must return one completed native PNG.")
            image = _read_image(item, home, thread_id)
            if finish_with_image:
                return image
    raise ArtworkGenerationError("Codex did not complete the artwork turn.")


def _events(app: _AppServer, early: list[dict[str, Any]]):
    yield from early
    while True:
        yield app.receive()
