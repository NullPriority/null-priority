from __future__ import annotations

"""Text-only Codex Desktop transport for a host-authorized game pilot."""

from collections import OrderedDict
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Lock
from time import monotonic

from .codex_artwork_provider import (
    _AppServer, _DISABLED_FEATURES, _MissingCodexThread, _OPENAI_URLS,
    _arguments, _child_environment, _events, _identifier, _object,
)
from .openai_artwork_provider import ArtworkGenerationError
from .request_auth import SHA256_HEX_RE
from .strict_json import reject_nonfinite_json, unique_json_object


_DEADLINE_SECONDS = 75.0
_DECK_DEADLINE_SECONDS = 110.0
_DECK_BACKGROUND_DEADLINE_SECONDS = 600.0
_DECK_EVENT_LIMIT = 65_536
_DECK_FINAL_LIMIT = 128 * 1024
_MAX_IDLE_WORKERS = 4
_MAX_WORKER_TURNS = 24
_WORKER_IDLE_SECONDS = 300
_FINAL_LIMIT = 16 * 1024
_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}")
_TOOL_FEATURES = (
    "image_generation", "code_mode_host", "image_generation_animation", "multi_agent", "multi_agent_v2",
    "multi_agent_v2_dynamic_tools", "remote_plugin", "skill_search", "sleep_tool", "tool_suggest",
    "request_permissions_tool", "standalone_web_search", "enable_mcp_apps", "agent_message_board",
    "agent_message_board_mcp", "unified_exec", "apps", "browser_use", "browser_use_external",
    "browser_use_full_cdp_access", "code_mode", "code_mode_only",
)
_PILOT_DISABLED_FEATURES = frozenset((*_DISABLED_FEATURES, *_TOOL_FEATURES))
_FEATURE_ROW = re.compile(r"([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*)[ \t]+[^\r\n]+[ \t]+(?:true|false)")
_SAFE_ITEMS = frozenset({"userMessage", "agentMessage", "reasoning", "contextCompaction"})
_TEXT_DELTAS = frozenset({
    "item/agentMessage/delta", "item/reasoning/summaryTextDelta", "item/reasoning/summaryPartAdded",
    "item/reasoning/textDelta",
})
_SCALAR_TYPES = {"integer": int, "string": str, "boolean": bool, "null": type(None)}
PilotConversation = tuple[str, str, int]
_LOG = logging.getLogger(__name__)

PILOT_STRATEGY = "Manage mana, land development, and timing. Check the board before committing resources and look for winning lines."
PILOT_INSTRUCTIONS = (
    "Choose one game action for your seat using the current match view and legal offers. "
    f"{PILOT_STRATEGY} "
    "Follow your deck plan in advisory_profile. Reassess when the board or legal offers change. "
    "For routine priority, check for a relevant response first. If none, pass promptly. "
    "When priority_pass is offered, prefer the latest listed safe stop before your next intended action. "
    "Never yield past a planned response, protection window or combat trick. "
    "Table talk is advice. Use no tools or hidden information. Return only the required JSON object."
)
_DECK_INSTRUCTIONS = (
    "Review or explain the supplied Commander deck according to the submitted task. "
    "Use the supplied card facts and return only the required JSON object. Use no tools."
)


class CodexPilotProviderError(RuntimeError):
    """A bounded Codex pilot attempt could not produce an authorized result."""

    def __init__(self, message: str, *, stage: str = "connect", kind: str = "protocol", renew_thread: bool = False):
        super().__init__(message)
        self.stage = stage
        self.kind = kind
        self.renew_thread = renew_thread


@contextmanager
def _at_stage(stage: str):
    try:
        yield
    except CodexPilotProviderError as exc:
        raise CodexPilotProviderError(
            str(exc), stage=stage, kind=exc.kind, renew_thread=exc.renew_thread,
        ) from None
    except _MissingCodexThread:
        raise CodexPilotProviderError(
            "Codex could not find the saved pilot chat.",
            stage=stage, kind="thread_local", renew_thread=True,
        ) from None
    except TimeoutError:
        raise CodexPilotProviderError(
            "The Codex pilot attempt timed out.", stage=stage, kind="timeout",
        ) from None
    except (ArtworkGenerationError, OSError, ValueError, TypeError, RecursionError):
        raise CodexPilotProviderError(
            "The Codex pilot transport could not complete the request.",
            stage=stage, kind="transport",
        ) from None


def _parse_feature_inventory(output: str) -> frozenset[str]:
    if not output or len(output) > 65536:
        raise CodexPilotProviderError("Codex did not provide a bounded feature inventory.")
    features = set()
    for line in output.splitlines():
        row = _FEATURE_ROW.fullmatch(line.strip())
        if row is None or row[1] in features:
            raise CodexPilotProviderError("Codex returned an invalid feature inventory.")
        features.add(row[1])
    if not features:
        raise CodexPilotProviderError("Codex returned an empty feature inventory.")
    return frozenset(features)


@lru_cache(maxsize=8)
def _runner_feature_names(binary: Path, home: Path, identity: tuple[int, ...]) -> frozenset[str]:
    # The file identity invalidates the cache when an installed runner is updated.
    del identity
    with TemporaryDirectory(prefix="null-priority-pilot-features-") as scratch:
        process = subprocess.run(
            [str(binary), "features", "list"], cwd=scratch, env=_child_environment(home),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            encoding="utf-8", errors="strict", timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    if process.returncode != 0:
        raise CodexPilotProviderError("The configured Codex runner could not verify its feature inventory.")
    return _parse_feature_inventory(process.stdout)


def _text_arguments(binary: Path, home: Path, disabled_features: frozenset[str]) -> list[str]:
    arguments = iter(_arguments(binary, home))
    result = []
    for argument in arguments:
        if argument in {"--enable", "--disable"}:
            next(arguments)  # Text applies its own checked set of feature overrides.
        else:
            result.append(argument)
    for name in sorted(disabled_features):
        result.extend(("--disable", name))
    return result


def _check_settings(config: dict, *, disabled_features: frozenset[str] = _PILOT_DISABLED_FEATURES) -> None:
    features = _object(config.get("features"))
    if (config.get("model_provider") != "openai" or config.get("web_search") != "disabled"
            or any(features.get(name) is not False for name in disabled_features)
            or any(name in features and features[name] is not False for name in _PILOT_DISABLED_FEATURES)):
        raise CodexPilotProviderError("Codex text-only safeguards could not be verified.")
    for key in ("mcp_servers", "mcpServers"):
        servers = config.get(key)
        if servers is not None and any(
            _object(server).get("enabled") is not False for server in _object(servers).values()
        ):
            raise CodexPilotProviderError("The Codex pilot requires all MCP servers disabled.")
    for field, expected in _OPENAI_URLS.items():
        value = config.get(field)
        if value is not None and (type(value) is not str or value.rstrip("/") != expected):
            raise CodexPilotProviderError("The Codex pilot requires managed OpenAI endpoints.")


@dataclass(frozen=True, slots=True)
class _Model:
    id: str
    label: str
    efforts: tuple[str, ...]
    normal_tier: str
    ultrafast_tier: str | None

    def public_row(self) -> dict:
        return {"id": self.id, "label": self.label, "reasoning_efforts": list(self.efforts),
                "ultrafast": self.ultrafast_tier is not None}


def _models(app: _AppServer) -> dict[str, _Model]:
    models = {}
    seen = set()
    cursor = None
    for _ in range(4):
        page = app.request("model/list", {"includeHidden": False, "limit": 50, "cursor": cursor})
        if not isinstance(page.get("data"), list) or len(page["data"]) > 50:
            raise CodexPilotProviderError("Codex returned an invalid model catalog.")
        for row in page["data"]:
            model = _model_row(_object(row))
            if model is not None:
                if model.id in models:
                    raise CodexPilotProviderError("Codex returned duplicate models.")
                models[model.id] = model
        cursor = page.get("nextCursor")
        if cursor is None:
            return models
        if type(cursor) is not str or not 0 < len(cursor) <= 256 or cursor in seen:
            raise CodexPilotProviderError("Codex returned an invalid model cursor.")
        seen.add(cursor)
    raise CodexPilotProviderError("The Codex model catalog exceeds the supported size.")


def _model_row(row: dict) -> _Model | None:
    modalities = row.get("inputModalities", ["text"])
    if type(modalities) is not list:
        raise CodexPilotProviderError("Codex returned invalid model input modalities.")
    if row.get("hidden") is not False or "text" not in modalities:
        return None
    model, label = row.get("model"), row.get("displayName")
    if (type(model) is not str or not _ID.fullmatch(model) or type(label) is not str or not 0 < len(label) <= 80
            or not label.isprintable()):
        raise CodexPilotProviderError("Codex returned an invalid model entry.")
    efforts = tuple(_object(value).get("reasoningEffort") for value in row.get("supportedReasoningEfforts", ()))
    if not efforts:
        return None
    if any(type(effort) is not str or not _ID.fullmatch(effort) for effort in efforts):
        raise CodexPilotProviderError("Codex returned an invalid reasoning effort.")
    normal = row.get("defaultServiceTier")
    if normal is not None and (type(normal) is not str or not _ID.fullmatch(normal)):
        raise CodexPilotProviderError("Codex returned an invalid default service tier.")
    tiers = {}
    for value in row.get("serviceTiers", ()):
        tier = _object(value)
        name, identity = tier.get("name"), tier.get("id")
        if type(identity) is not str or not _ID.fullmatch(identity) or type(name) is not str or identity in tiers:
            raise CodexPilotProviderError("Codex returned an invalid advertised service tier.")
        tiers[identity] = re.sub(r"[^a-z]", "", name.casefold())
    fast = tuple(identity for identity, name in tiers.items() if name == "ultrafast" or identity == "ultrafast")
    if len(fast) > 1 or fast == ("default",):
        raise CodexPilotProviderError("Codex returned ambiguous Ultrafast tiers.")
    if normal == "ultrafast" or normal in fast:
        normal = next((identity for identity, name in tiers.items() if name in {"standard", "default", "normal"}), None)
    # Desktop resolves an unconfigured catalog default to the explicit default
    # wire tier. Request it even on resume to reset any prior Ultrafast turn.
    return _Model(model, label, tuple(dict.fromkeys(efforts)), normal or "default", fast[0] if fast else None)


def _response_fields(schema: dict) -> dict[str, type]:
    if (type(schema) is not dict or set(schema) != {"type", "properties", "required", "additionalProperties"}
            or schema["type"] != "object" or schema["additionalProperties"] is not False):
        raise CodexPilotProviderError("Codex requires a closed pilot response schema.")
    properties, required = schema["properties"], schema["required"]
    if (type(properties) is not dict or not 1 <= len(properties) <= 8 or type(required) is not list
            or any(type(key) is not str for key in required) or len(required) != len(properties)
            or set(required) != set(properties)):
        raise CodexPilotProviderError("Every Codex pilot response field must be required.")
    fields = {}
    for key, field in properties.items():
        if (type(key) is not str or not _ID.fullmatch(key) or type(field) is not dict or set(field) != {"type"}
                or type(field["type"]) is not str or field["type"] not in _SCALAR_TYPES):
            raise CodexPilotProviderError("The Codex pilot response schema uses unsupported fields.")
        fields[key] = _SCALAR_TYPES[field["type"]]
    return fields


def _structured_response(text: str, fields: dict[str, type], *, max_bytes: int = _FINAL_LIMIT) -> dict:
    if type(text) is not str or len(text.encode("utf-8")) > max_bytes:
        raise CodexPilotProviderError("Codex exceeded the response size limit.", kind="response_size")
    try:
        value = json.loads(text, object_pairs_hook=unique_json_object, parse_constant=reject_nonfinite_json)
    except (ValueError, RecursionError):
        raise CodexPilotProviderError("Codex returned invalid pilot JSON.") from None
    if type(value) is not dict or set(value) != set(fields) or any(type(value[key]) is not kind for key, kind in fields.items()):
        raise CodexPilotProviderError("Codex returned a pilot response outside the requested schema.")
    return value


def _approved_instructions(home: Path) -> Path | None:
    """Allow an operator-pinned global file only, never project instructions."""
    expected = os.environ.get("QUORUNE_CODEX_PILOT_AGENTS_SHA256", "")
    if not SHA256_HEX_RE.fullmatch(expected):
        return None
    path = home / "AGENTS.md"
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 32768:
            return None
        return path if sha256(path.read_bytes()).hexdigest() == expected else None
    except OSError:
        return None


def _open_thread(
    app: _AppServer, project: Path, model: str, effort: str, tier: str, thread_id: str | None, *,
    home: Path, instructions: str = PILOT_INSTRUCTIONS,
) -> str:
    params = {
        "cwd": str(project), "approvalPolicy": "never", "sandbox": "read-only", "model": model,
        "modelProvider": "openai", "serviceTier": tier, "config": {"model_reasoning_effort": effort},
        "baseInstructions": instructions,
    }
    approved = _approved_instructions(home)
    if thread_id is None:
        result = app.request("thread/start", {**params, "ephemeral": False})
    else:
        result = app.request("thread/resume", {**params, "threadId": thread_id, "excludeTurns": True})
    sources = result.get("instructionSources", [])
    if sources and (not approved or sources != [str(approved)] or _approved_instructions(home) != approved):
        raise CodexPilotProviderError("Unexpected Codex instruction sources.", kind="instructions")
    thread = _object(result.get("thread"))
    actual_id = _identifier(thread.get("id"))
    sandbox = _object(result.get("sandbox"))
    if (thread_id is not None and actual_id != thread_id or thread.get("ephemeral") is not False
            or result.get("modelProvider") != "openai" or result.get("model") != model
            or result.get("reasoningEffort") != effort or result.get("serviceTier") != tier
            or result.get("approvalPolicy") != "never" or sandbox.get("type") != "readOnly"
            or sandbox.get("networkAccess", False) is not False or Path(result.get("cwd", "")) != project):
        raise CodexPilotProviderError("Codex did not confirm the requested pilot thread or settings.")
    return actual_id


def _completed_text(
    app: _AppServer, early: list[dict], thread_id: str, turn_id: str, *, require_frame: bool = False, usage=None,
) -> tuple[str, bool]:
    final = None
    legacy_final = None
    compacted = False
    for event in _events(app, early):
        method = event.get("method")
        if method == "thread/tokenUsage/updated" and usage is not None:
            meta = event.get("params")
            if (isinstance(meta, dict) and meta.get("threadId") == thread_id and meta.get("turnId") == turn_id
                    and isinstance(meta.get("tokenUsage"), dict)):
                total = meta["tokenUsage"].get("total")
                if isinstance(total, dict):
                    usage.update(total)
                    last = meta["tokenUsage"].get("last")
                    if isinstance(last, dict):
                        usage["_context_size"] = last.get("totalTokens")
            continue
        if method == "thread/compacted":
            if _object(event.get("params")).get("threadId") != thread_id:
                raise CodexPilotProviderError("Codex compacted a different pilot thread.")
            compacted = True
        if method in {"model/rerouted", "rawResponseItem/completed", "turn/plan/updated"}:
            raise CodexPilotProviderError("Codex reported an unsupported pilot event.")
        if method in {"item/started", "item/completed", "turn/started", "turn/completed"} or method in _TEXT_DELTAS:
            params = _object(event.get("params"))
            if params.get("threadId") != thread_id:
                raise CodexPilotProviderError("Codex returned a different pilot thread.")
            if method in {"turn/started", "turn/completed"}:
                turn = _object(params.get("turn"))
                if turn.get("id") != turn_id:
                    raise CodexPilotProviderError("Codex returned a different pilot turn.")
                if method != "turn/completed":
                    continue
                error = turn.get("error")
                if (turn.get("status") == "failed" and isinstance(error, dict)
                        and error.get("codexErrorInfo") == "contextWindowExceeded"):
                    raise CodexPilotProviderError(
                        "The pilot chat reached its context limit.",
                        kind="thread_local", renew_thread=True,
                    )
                if turn.get("status") != "completed" or error is not None:
                    raise CodexPilotProviderError("The Codex pilot turn did not complete.")
                items = [_object(item).get("type") for item in turn.get("items", ())]
                compacted = compacted or "contextCompaction" in items
                if any(item not in _SAFE_ITEMS for item in items):
                    raise CodexPilotProviderError("Codex used a tool outside the pilot contract.")
                if final is None and legacy_final is None:
                    raise CodexPilotProviderError("Codex did not return a final pilot response.")
                if compacted and require_frame:
                    raise CodexPilotProviderError("The pilot frame was compacted; retry with the full view.")
                return (final if final is not None else legacy_final), compacted
            if params.get("turnId") != turn_id:
                raise CodexPilotProviderError("Codex returned a different pilot turn.")
            if method in _TEXT_DELTAS:
                continue
            item = _object(params.get("item"))
            if item.get("type") == "contextCompaction":
                compacted = True
            if item.get("type") not in _SAFE_ITEMS:
                raise CodexPilotProviderError("Codex used a tool outside the pilot contract.")
            if method == "item/completed" and item.get("type") == "agentMessage":
                if type(item.get("text")) is not str or item.get("memoryCitation") is not None:
                    raise CodexPilotProviderError("Codex returned an invalid pilot message.")
                phase = item.get("phase")
                if phase == "final_answer" and final is None:
                    final = item["text"]
                elif phase is None and legacy_final is None:
                    legacy_final = item["text"]
                elif phase != "commentary":
                    raise CodexPilotProviderError("Codex returned ambiguous final pilot messages.")
        elif type(method) is str and method.startswith("item/"):
            raise CodexPilotProviderError("Codex used an item outside the pilot contract.")
    raise CodexPilotProviderError("The Codex pilot did not return a completed turn.")


def _verified_account_and_config(
    app: _AppServer, project: Path, *, disabled_features: frozenset[str], idle_identity: str | None = None,
) -> bytes:
    idle_events: list[dict] | None = [] if idle_identity is not None else None
    account = app.request("account/read", {"refreshToken": False}, events=idle_events).get("account")
    if not isinstance(account, dict) or account.get("type") != "chatgpt":
        raise CodexPilotProviderError("A managed ChatGPT sign-in is required for Codex pilots.")
    config = app.request("config/read", {"cwd": str(project), "includeLayers": False}, events=idle_events)
    _check_settings(_object(config.get("config")), disabled_features=disabled_features)
    for event in idle_events or ():
        method = event.get("method")
        if method == "account/rateLimits/updated":
            continue
        if (method in {"thread/status/changed", "thread/tokenUsage/updated"}
                and _object(event.get("params")).get("threadId") == idle_identity):
            continue
        raise CodexPilotProviderError("Codex returned an unexpected event between pilot turns.")
    return sha256(json.dumps(account, sort_keys=True, ensure_ascii=True).encode("ascii")).digest()


def _validate_choose_inputs(
    *, prompt: str, model: str, reasoning_effort: str, ultrafast: bool, thread_id: str | None,
    conversation: PilotConversation | None, deck_task: bool, background: bool, warm_prompt: str | None,
) -> None:
    if deck_task and (thread_id is not None or conversation is not None):
        raise CodexPilotProviderError("Deck advice requires a separate conversation.")
    if background and not deck_task:
        raise CodexPilotProviderError("Only deck advice supports a background response deadline.")
    if type(prompt) is not str or not prompt.strip():
        raise CodexPilotProviderError("The Codex pilot requires a nonempty text decision.", stage="input")
    try:
        prompt.encode("utf-8")
    except UnicodeError:
        raise CodexPilotProviderError("The Codex pilot decision text is invalid.", stage="input") from None
    if (type(model) is not str or not _ID.fullmatch(model) or type(reasoning_effort) is not str
            or not _ID.fullmatch(reasoning_effort) or type(ultrafast) is not bool):
        raise CodexPilotProviderError("Invalid Codex pilot model, effort or speed.")
    if thread_id is not None:
        try:
            _identifier(thread_id)
        except (ArtworkGenerationError, ValueError):
            raise CodexPilotProviderError("Invalid Codex pilot thread identifier.") from None
    if warm_prompt is not None and (deck_task or conversation is None or thread_id is None
                                    or type(warm_prompt) is not str or not warm_prompt.strip()):
        raise CodexPilotProviderError("A compact decision requires a live seat conversation.", stage="input")


@dataclass(slots=True)
class _PilotWorker:
    scope: ExitStack
    app: _AppServer
    project: Path
    home: Path
    account: bytes
    disabled_features: frozenset[str]
    identity: str
    model: str
    effort: str
    ultrafast: bool
    tier: str
    expires: float
    turns: int


class CodexPilotProvider:
    def __init__(self, binary: Path, *, project_parent: Path | None = None):
        if not isinstance(binary, Path) or not binary.is_absolute() or binary.name.casefold() != "codex.exe":
            raise CodexPilotProviderError("Configure the absolute path to the Codex Desktop executable.")
        if project_parent is not None and not project_parent.is_absolute():
            raise CodexPilotProviderError("Configure an absolute parent for the Codex pilot project.")
        self.usage_sink = None
        self.binary = binary
        self.project_dir = (project_parent or Path.home()) / "Null Priority Pilots"
        self.slots = BoundedSemaphore(2)
        self._lock = Lock()
        self._idle: OrderedDict[PilotConversation, _PilotWorker] = OrderedDict()
        self._leases: dict[object, str] = {}
        self._closed = False

    @contextmanager
    def _request_slot(self, conversation: PilotConversation | None = None):
        if not self.slots.acquire(blocking=False):
            raise CodexPilotProviderError("Codex pilot capacity is busy.")
        lease = object()
        try:
            with self._lock:
                if self._closed:
                    raise CodexPilotProviderError("Codex pilots are shutting down.")
                if conversation is not None:
                    self._leases[lease] = conversation[0]
            yield lease
        finally:
            with self._lock:
                self._leases.pop(lease, None)
            self.slots.release()

    @staticmethod
    def _dispose(workers: list[_PilotWorker]) -> None:
        for worker in workers:
            with suppress(CodexPilotProviderError):
                worker.scope.close()

    def retire_game(self, game_id: str) -> None:
        with self._lock:
            for lease, owner in tuple(self._leases.items()):
                if owner == game_id:
                    del self._leases[lease]
            workers = [self._idle.pop(key) for key in tuple(self._idle) if key[0] == game_id]
        self._dispose(workers)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            workers = list(self._idle.values())
            self._idle.clear()
        self._dispose(workers)

    def _take_worker(self, conversation: PilotConversation | None) -> _PilotWorker | None:
        with self._lock:
            now = monotonic()
            expired = [self._idle.pop(key) for key, worker in tuple(self._idle.items()) if worker.expires <= now]
            worker = self._idle.pop(conversation, None) if conversation is not None else None
        self._dispose(expired)
        return worker

    def _park_worker(self, conversation: PilotConversation, lease: object, worker: _PilotWorker) -> None:
        with self._lock:
            if self._closed or lease not in self._leases:
                discard = [worker]
            else:
                prior = self._idle.pop(conversation, None)
                discard = [prior] if prior is not None else []
                self._idle[conversation] = worker
                if len(self._idle) > _MAX_IDLE_WORKERS:
                    discard.append(self._idle.popitem(last=False)[1])
        self._dispose(discard)

    @contextmanager
    def _session(self):
        try:
            deadline = monotonic() + _DEADLINE_SECONDS
            home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve(strict=True)
            self.project_dir.mkdir(parents=True, exist_ok=True)
            if self.project_dir.is_symlink() or self.project_dir.is_junction():
                raise CodexPilotProviderError("The managed Codex pilot project directory is redirected.")
            project = self.project_dir.resolve(strict=True)
            binary = self.binary.resolve(strict=True)
            stamp = binary.stat()
            supported = _runner_feature_names(binary, home, (stamp.st_dev, stamp.st_ino, stamp.st_mtime_ns, stamp.st_size))
            disabled_features = _PILOT_DISABLED_FEATURES & supported
            with TemporaryDirectory(prefix="null-priority-pilot-") as directory:
                scratch = Path(directory).resolve()
                process = subprocess.Popen(
                    _text_arguments(binary, home, disabled_features),
                    cwd=scratch, env=_child_environment(home), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                app = _AppServer(process, deadline, max_request_bytes=None)
                try:
                    app.start()
                    app.request("initialize", {"clientInfo": {"name": "null_priority_pilot", "version": "1.0.0"},
                                               "capabilities": {"experimentalApi": False}})
                    app.send("initialized")
                    account = _verified_account_and_config(app, project, disabled_features=disabled_features)
                    yield app, project, home, account, disabled_features
                finally:
                    app.close()
        except TimeoutError:
            raise CodexPilotProviderError("The Codex pilot attempt timed out.", kind="timeout") from None
        except (ArtworkGenerationError, OSError, ValueError, TypeError, RecursionError):
            raise CodexPilotProviderError(
                "The Codex pilot transport could not complete the request.", kind="transport",
            ) from None
    def catalog(self) -> list[dict]:
        with self._request_slot(), self._session() as (app, _project, _home, _account, _disabled_features):
            return [model.public_row() for model in _models(app).values()]

    def _prepare_worker(
        self, scope: ExitStack, worker: _PilotWorker | None, *, model: str, reasoning_effort: str,
        ultrafast: bool, thread_id: str | None, deck_task: bool,
    ):
        if worker is None:
            app, project, home, account, disabled_features = scope.enter_context(self._session())
            with _at_stage("model/list"):
                entry = _models(app).get(model)
                if entry is None or reasoning_effort not in entry.efforts or ultrafast and entry.ultrafast_tier is None:
                    raise CodexPilotProviderError("Codex does not advertise the requested model, effort or Ultrafast tier.")
            tier = entry.ultrafast_tier if ultrafast else entry.normal_tier
            with _at_stage("thread/resume" if thread_id is not None else "thread/start"):
                identity = _open_thread(
                    app, project, model, reasoning_effort, tier, thread_id,
                    home=home, instructions=_DECK_INSTRUCTIONS if deck_task else PILOT_INSTRUCTIONS,
                )
            return app, project, home, account, disabled_features, identity, tier, 0
        app, project, home, account = worker.app, worker.project, worker.home, worker.account
        disabled_features = worker.disabled_features
        with _at_stage("connect"):
            if (self.project_dir.is_symlink() or self.project_dir.is_junction()
                    or self.project_dir.resolve(strict=True) != project
                    or Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve(strict=True) != home
                    or _verified_account_and_config(
                        app, project, disabled_features=disabled_features, idle_identity=worker.identity,
                    ) != account):
                raise CodexPilotProviderError("The verified Codex pilot environment changed.")
        return app, project, home, account, disabled_features, worker.identity, worker.tier, worker.turns

    def choose(self, *, prompt: str, schema: dict, model: str, reasoning_effort: str, ultrafast: bool,
               thread_id: str | None, conversation: PilotConversation | None = None,
               deck_task: bool = False, background: bool = False, warm_prompt: str | None = None) -> tuple[dict, str]:
        fields = _response_fields(schema)
        _validate_choose_inputs(
            prompt=prompt, model=model, reasoning_effort=reasoning_effort, ultrafast=ultrafast,
            thread_id=thread_id, conversation=conversation, deck_task=deck_task,
            background=background, warm_prompt=warm_prompt,
        )
        started_at = monotonic()
        with self._request_slot(conversation) as lease:
            worker = self._take_worker(conversation)
            if worker is not None and (
                (worker.identity, worker.model, worker.effort, worker.ultrafast)
                != (thread_id, model, reasoning_effort, ultrafast)
                or not worker.app.begin_attempt(monotonic() + _DEADLINE_SECONDS)
            ):
                self._dispose([worker])
                worker = None
            scope = worker.scope if worker is not None else ExitStack()
            with scope:
                app, project, home, account, disabled_features, identity, tier, turns = self._prepare_worker(
                    scope, worker, model=model, reasoning_effort=reasoning_effort,
                    ultrafast=ultrafast, thread_id=thread_id, deck_task=deck_task,
                )
                ready_at = monotonic()
                use_warm_prompt = worker is not None and warm_prompt is not None
                decision_text = warm_prompt if use_warm_prompt else prompt
                early: list[dict] = []
                with _at_stage("turn/start"):
                    deck_seconds = _DECK_BACKGROUND_DEADLINE_SECONDS if background else _DECK_DEADLINE_SECONDS
                    if deck_task and not app.begin_attempt(
                        started_at + deck_seconds, event_limit=_DECK_EVENT_LIMIT,
                    ):
                        raise CodexPilotProviderError("The Codex deck connection closed before the turn.")
                    started = app.request("turn/start", {
                        "threadId": identity, "model": model, "effort": reasoning_effort, "serviceTier": tier,
                        "input": [{"type": "text", "text": decision_text, "text_elements": []}], "outputSchema": schema,
                    }, events=early)
                    turn_id = _identifier(_object(started.get("turn")).get("id"))
                usage = {}
                text = ""
                try:
                    with _at_stage("turn/completed"):
                        text, compacted = _completed_text(app, early, identity, turn_id,
                                                         require_frame=use_warm_prompt, usage=usage)
                finally:
                    kind = "game" if conversation else "primer" if "markdown" in fields else "review"
                    if self.usage_sink and (conversation or deck_task and ("markdown" in fields or "review" in fields)):
                        size = sum(len(value.encode("utf-8")) for value in (decision_text, text, json.dumps(schema)))
                        context_size = usage.pop("_context_size", None)
                        self.usage_sink(conversation, identity, usage, (size + 3) // 4, model=model, context_size=context_size,
                                        effort=reasoning_effort, fast=ultrafast, kind=kind)
                with _at_stage("response"):
                    response = _structured_response(text, fields, max_bytes=_DECK_FINAL_LIMIT if deck_task else _FINAL_LIMIT)
                if conversation is not None and not compacted and turns + 1 < _MAX_WORKER_TURNS:
                    self._park_worker(conversation, lease, _PilotWorker(
                        scope.pop_all(), app, project, home, account, disabled_features,
                        identity, model, reasoning_effort, ultrafast,
                        tier, monotonic() + _WORKER_IDLE_SECONDS, turns + 1,
                    ))
                _LOG.debug("Codex pilot backend reused=%s setup_ms=%.1f turn_ms=%.1f",
                           worker is not None, (ready_at - started_at) * 1000, (monotonic() - ready_at) * 1000)
                return response, identity
