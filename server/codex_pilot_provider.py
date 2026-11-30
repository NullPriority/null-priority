from __future__ import annotations

"""Text-only Codex Desktop transport for a host-authorized game pilot."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from time import monotonic

from .codex_artwork_provider import (
    _AppServer, _DISABLED_FEATURES, _MissingCodexThread, _OPENAI_URLS,
    _arguments, _child_environment, _events, _identifier, _object,
)
from .openai_artwork_provider import ArtworkGenerationError


_DEADLINE_SECONDS = 75.0
_PROMPT_WIRE_LIMIT = 56 * 1024
_FINAL_LIMIT = 16 * 1024
_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}")
_TOOL_FEATURES = (
    "image_generation", "code_mode_host", "image_generation_animation", "multi_agent", "multi_agent_v2",
    "multi_agent_v2_dynamic_tools", "remote_plugin", "skill_search", "sleep_tool", "tool_suggest",
    "request_permissions_tool", "standalone_web_search", "enable_mcp_apps", "agent_message_board",
    "agent_message_board_mcp", "unified_exec",
)
_SAFE_ITEMS = frozenset({"userMessage", "agentMessage", "reasoning", "contextCompaction"})
_TEXT_DELTAS = frozenset({
    "item/agentMessage/delta", "item/reasoning/summaryTextDelta", "item/reasoning/summaryPartAdded",
    "item/reasoning/textDelta",
})
_SCALAR_TYPES = {"integer": int, "string": str, "boolean": bool, "null": type(None)}
_INSTRUCTIONS = "Choose one game action using only the provided seat view. Return only the required JSON object. Use no tools."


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


def _text_arguments(binary: Path, home: Path) -> list[str]:
    arguments = _arguments(binary, home)
    # Start from the artwork transport's already scoped MCP and shell options.
    # Its enabled features are image-specific and must be disabled for text.
    arguments = ["--disable" if argument == "--enable" else argument for argument in arguments]
    for feature in _TOOL_FEATURES[2:]:
        arguments.extend(("--disable", feature))
    return arguments


def _check_settings(config: dict) -> None:
    features = _object(config.get("features"))
    if (config.get("model_provider") != "openai" or config.get("web_search") != "disabled"
            or any(features.get(name) is not False for name in (*_DISABLED_FEATURES, *_TOOL_FEATURES))):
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


def _unique_pairs(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError
    return values


def _nonfinite(_value):
    raise ValueError


def _structured_response(text: str, fields: dict[str, type]) -> dict:
    if type(text) is not str or len(text.encode("utf-8")) > _FINAL_LIMIT:
        raise CodexPilotProviderError("Codex did not return bounded pilot text.")
    try:
        value = json.loads(text, object_pairs_hook=_unique_pairs, parse_constant=_nonfinite)
    except (ValueError, RecursionError):
        raise CodexPilotProviderError("Codex returned invalid pilot JSON.") from None
    if type(value) is not dict or set(value) != set(fields) or any(type(value[key]) is not kind for key, kind in fields.items()):
        raise CodexPilotProviderError("Codex returned a pilot response outside the requested schema.")
    return value


def _open_thread(app: _AppServer, project: Path, model: str, effort: str, tier: str, thread_id: str | None) -> str:
    params = {
        "cwd": str(project), "approvalPolicy": "never", "sandbox": "read-only", "model": model,
        "modelProvider": "openai", "serviceTier": tier, "config": {"model_reasoning_effort": effort},
        "baseInstructions": _INSTRUCTIONS,
    }
    if thread_id is None:
        result = app.request("thread/start", {**params, "ephemeral": False})
    else:
        result = app.request("thread/resume", {**params, "threadId": thread_id, "excludeTurns": True})
    thread = _object(result.get("thread"))
    actual_id = _identifier(thread.get("id"))
    sandbox = _object(result.get("sandbox"))
    if (thread_id is not None and actual_id != thread_id or thread.get("ephemeral") is not False
            or result.get("modelProvider") != "openai" or result.get("model") != model
            or result.get("reasoningEffort") != effort or result.get("serviceTier") != tier
            or result.get("approvalPolicy") != "never" or sandbox.get("type") != "readOnly"
            or sandbox.get("networkAccess", False) is not False or Path(result.get("cwd", "")) != project
            or result.get("instructionSources", [])):
        raise CodexPilotProviderError("Codex did not confirm the requested pilot thread or settings.")
    return actual_id


def _completed_text(app: _AppServer, early: list[dict], thread_id: str, turn_id: str) -> str:
    final = None
    legacy_final = None
    for event in _events(app, early):
        method = event.get("method")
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
                if any(_object(item).get("type") not in _SAFE_ITEMS for item in turn.get("items", ())):
                    raise CodexPilotProviderError("Codex used a tool outside the pilot contract.")
                if final is None and legacy_final is None:
                    raise CodexPilotProviderError("Codex did not return a final pilot response.")
                return final if final is not None else legacy_final
            if params.get("turnId") != turn_id:
                raise CodexPilotProviderError("Codex returned a different pilot turn.")
            if method in _TEXT_DELTAS:
                continue
            item = _object(params.get("item"))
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


class CodexPilotProvider:
    def __init__(self, binary: Path, *, project_parent: Path | None = None):
        if not isinstance(binary, Path) or not binary.is_absolute() or binary.name.casefold() != "codex.exe":
            raise CodexPilotProviderError("Configure the absolute path to the Codex Desktop executable.")
        if project_parent is not None and not project_parent.is_absolute():
            raise CodexPilotProviderError("Configure an absolute parent for the Codex pilot project.")
        self.binary = binary
        self.project_dir = (project_parent or Path.home()) / "Null Priority Pilots"
        self.slots = BoundedSemaphore(2)

    @contextmanager
    def _session(self):
        if not self.slots.acquire(blocking=False):
            raise CodexPilotProviderError("Codex pilot capacity is busy.")
        try:
            deadline = monotonic() + _DEADLINE_SECONDS
            home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve(strict=True)
            self.project_dir.mkdir(parents=True, exist_ok=True)
            if self.project_dir.is_symlink() or self.project_dir.is_junction():
                raise CodexPilotProviderError("The managed Codex pilot project directory is redirected.")
            project = self.project_dir.resolve(strict=True)
            with TemporaryDirectory(prefix="null-priority-pilot-") as directory:
                scratch = Path(directory).resolve()
                process = subprocess.Popen(
                    _text_arguments(self.binary.resolve(strict=True), home),
                    cwd=scratch, env=_child_environment(home), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                app = _AppServer(process, deadline)
                try:
                    app.start()
                    app.request("initialize", {"clientInfo": {"name": "null_priority_pilot", "version": "1.0.0"},
                                               "capabilities": {"experimentalApi": False}})
                    app.send("initialized")
                    account = app.request("account/read", {"refreshToken": False}).get("account")
                    if not isinstance(account, dict) or account.get("type") != "chatgpt":
                        raise CodexPilotProviderError("A managed ChatGPT sign-in is required for Codex pilots.")
                    config = app.request("config/read", {"cwd": str(project), "includeLayers": False})
                    _check_settings(_object(config.get("config")))
                    yield app, project
                finally:
                    app.close()
        except TimeoutError:
            raise CodexPilotProviderError("The Codex pilot attempt timed out.", kind="timeout") from None
        except (ArtworkGenerationError, OSError, ValueError, TypeError, RecursionError):
            raise CodexPilotProviderError(
                "The Codex pilot transport could not complete the request.", kind="transport",
            ) from None
        finally:
            self.slots.release()

    def catalog(self) -> list[dict]:
        with self._session() as (app, _project):
            return [model.public_row() for model in _models(app).values()]

    def choose(self, *, prompt: str, schema: dict, model: str, reasoning_effort: str, ultrafast: bool,
               thread_id: str | None) -> tuple[dict, str]:
        fields = _response_fields(schema)
        if type(prompt) is not str or not prompt.strip() or len(json.dumps(prompt).encode("utf-8")) > _PROMPT_WIRE_LIMIT:
            raise CodexPilotProviderError("The Codex pilot prompt exceeds the supported text bounds.")
        if (type(model) is not str or not _ID.fullmatch(model) or type(reasoning_effort) is not str
                or not _ID.fullmatch(reasoning_effort) or type(ultrafast) is not bool):
            raise CodexPilotProviderError("Invalid Codex pilot model, effort or speed.")
        if thread_id is not None:
            try:
                _identifier(thread_id)
            except (ArtworkGenerationError, ValueError):
                raise CodexPilotProviderError("Invalid Codex pilot thread identifier.") from None
        with self._session() as (app, project):
            with _at_stage("model/list"):
                entry = _models(app).get(model)
                if entry is None or reasoning_effort not in entry.efforts or ultrafast and entry.ultrafast_tier is None:
                    raise CodexPilotProviderError("Codex does not advertise the requested model, effort or Ultrafast tier.")
            tier = entry.ultrafast_tier if ultrafast else entry.normal_tier
            resuming = thread_id is not None
            with _at_stage("thread/resume" if resuming else "thread/start"):
                identity = _open_thread(app, project, model, reasoning_effort, tier, thread_id)
            early = []
            with _at_stage("turn/start"):
                started = app.request("turn/start", {
                    "threadId": identity, "model": model, "effort": reasoning_effort, "serviceTier": tier,
                    "input": [{"type": "text", "text": prompt, "text_elements": []}], "outputSchema": schema,
                }, events=early)
                turn_id = _identifier(_object(started.get("turn")).get("id"))
            with _at_stage("turn/completed"):
                text = _completed_text(app, early, identity, turn_id)
            with _at_stage("response"):
                return _structured_response(text, fields), identity
