from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence


CODEX_PILOT_SEATS = ("A", "B", "C", "D")
CODEX_PILOT_PROVIDER = "codex_subagent"


class CodexCliError(RuntimeError):
    """A fail-closed Codex transport or identity error."""


@dataclass(frozen=True, slots=True)
class CodexTurnResult:
    thread_id: str
    message: str
    input_tokens: int | None
    cached_input_tokens: int | None
    output_tokens: int | None
    reasoning_output_tokens: int | None
    latency_ms: float
    tool_calls: tuple[str, ...] = ()


class CodexPilotClient(Protocol):
    provider_identity_verified: bool
    model_identity_verified: bool
    provider_version: str | None

    def start(self, seat: str, prompt: str, *, timeout: float) -> CodexTurnResult:
        ...

    def resume(
        self,
        thread_id: str,
        prompt: str,
        *,
        response_schema: Path,
        timeout: float,
    ) -> CodexTurnResult:
        ...


class CodexExecClient:
    """Noninteractive persistent Codex CLI transport with no pilot tools."""

    def __init__(
        self,
        *,
        project_root: str | Path,
        executable: str = "codex",
        model: str = "gpt-5.6-sol",
        reasoning_effort: str = "low",
        service_tier: str = "priority",
    ):
        resolved = shutil.which(executable)
        if resolved is None:
            raise CodexCliError(f"Codex executable not found: {executable!r}")
        self.executable = resolved
        self.project_root = Path(project_root).resolve()
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.service_tier = service_tier
        self.provider_version = self._read_version()
        self.provider_identity_verified = bool(
            self.provider_version
            and self.provider_version.lower().startswith("codex-cli ")
        )
        # The CLI invocation fixes the model explicitly on every turn. Codex
        # does not currently return a separate model identifier in its JSONL.
        self.model_identity_verified = self.provider_identity_verified

    def _read_version(self) -> str | None:
        result = subprocess.run(
            [self.executable, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        if result.returncode:
            return None
        return result.stdout.strip() or None

    def _config_args(self) -> list[str]:
        return [
            "-m",
            self.model,
            "-c",
            f'model_reasoning_effort="{self.reasoning_effort}"',
            "-c",
            f'service_tier="{self.service_tier}"',
            "-c",
            'approval_policy="never"',
            "-c",
            'sandbox_mode="read-only"',
            "-c",
            "features.multi_agent=false",
            "-c",
            "features.shell_tool=false",
            "-c",
            "features.apps=false",
        ]

    def start_command(self) -> list[str]:
        return [
            self.executable,
            "exec",
            "--json",
            "--ignore-user-config",
            *self._config_args(),
            "-s",
            "read-only",
            "-C",
            str(self.project_root),
            "-",
        ]

    def resume_command(
        self,
        thread_id: str,
        response_schema: Path,
    ) -> list[str]:
        return [
            self.executable,
            "exec",
            "resume",
            "--json",
            "--ignore-user-config",
            *self._config_args(),
            "--output-schema",
            str(response_schema.resolve()),
            thread_id,
            "-",
        ]

    @staticmethod
    def _tool_name(event: Mapping[str, Any]) -> str | None:
        item = event.get("item")
        if not isinstance(item, Mapping):
            return None
        item_type = str(item.get("type") or "")
        lowered = item_type.lower()
        if any(
            marker in lowered
            for marker in (
                "tool",
                "function_call",
                "command_execution",
                "mcp",
            )
        ):
            return str(
                item.get("tool")
                or item.get("name")
                or item.get("server")
                or item_type
            )
        return None

    def _run(
        self,
        command: Sequence[str],
        prompt: str,
        *,
        timeout: float,
    ) -> CodexTurnResult:
        started = time.perf_counter()
        try:
            result = subprocess.run(
                list(command),
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise CodexCliError(
                f"Codex pilot invocation exceeded {timeout:g} seconds"
            ) from exc
        latency_ms = (time.perf_counter() - started) * 1000
        events: list[dict[str, Any]] = []
        for raw_line in result.stdout.splitlines():
            try:
                value = json.loads(raw_line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                events.append(value)
        if result.returncode:
            errors = [
                str(event.get("message") or event.get("error") or "")
                for event in events
                if event.get("type") in {"error", "turn.failed"}
            ]
            detail = next((value for value in errors if value), "")
            if not detail:
                detail = result.stderr.strip()
            raise CodexCliError(
                f"Codex pilot invocation failed ({result.returncode}): "
                f"{detail[:1200]}"
            )
        thread_ids = {
            str(event["thread_id"])
            for event in events
            if event.get("type") == "thread.started"
            and event.get("thread_id")
        }
        if len(thread_ids) != 1:
            raise CodexCliError(
                "Codex JSONL did not expose exactly one stable thread ID"
            )
        messages = [
            str(item.get("text") or "")
            for event in events
            if event.get("type") == "item.completed"
            and isinstance((item := event.get("item")), Mapping)
            and item.get("type") == "agent_message"
        ]
        if not messages or not messages[-1]:
            raise CodexCliError("Codex JSONL did not contain a final response")
        usage: Mapping[str, Any] = {}
        for event in events:
            if event.get("type") == "turn.completed" and isinstance(
                event.get("usage"), Mapping
            ):
                usage = event["usage"]
        tools = tuple(
            name
            for event in events
            if (name := self._tool_name(event)) is not None
        )
        return CodexTurnResult(
            thread_id=next(iter(thread_ids)),
            message=messages[-1],
            input_tokens=_optional_int(usage.get("input_tokens")),
            cached_input_tokens=_optional_int(
                usage.get("cached_input_tokens")
            ),
            output_tokens=_optional_int(usage.get("output_tokens")),
            reasoning_output_tokens=_optional_int(
                usage.get("reasoning_output_tokens")
            ),
            latency_ms=latency_ms,
            tool_calls=tools,
        )

    def start(self, seat: str, prompt: str, *, timeout: float) -> CodexTurnResult:
        return self._run(self.start_command(), prompt, timeout=timeout)

    def resume(
        self,
        thread_id: str,
        prompt: str,
        *,
        response_schema: Path,
        timeout: float,
    ) -> CodexTurnResult:
        result = self._run(
            self.resume_command(thread_id, response_schema),
            prompt,
            timeout=timeout,
        )
        if result.thread_id != thread_id:
            raise CodexCliError(
                "Codex resumed a replacement thread; the arena stopped"
            )
        return result


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    return int(value)
