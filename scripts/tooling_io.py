"""Shared stdlib-only git, JSON, and SHA-256 file helpers for scripts/."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Any, Callable, Sequence


def _build_git_command(
    root: Path | str,
    args: Sequence[str],
    *,
    no_optional_locks: bool,
    disable_fsmonitor: bool,
    use_dash_c: bool,
) -> list[str]:
    command = ["git"]
    if no_optional_locks:
        command.append("--no-optional-locks")
    if disable_fsmonitor:
        command.extend(["-c", "core.fsmonitor=false"])
    if use_dash_c:
        command.extend(["-C", str(root)])
    command.extend(args)
    return command


def run_git(
    root: Path | str,
    *args: str,
    check: bool = True,
    allowed: Sequence[int] | None = None,
    return_result: bool = False,
    text: bool = False,
    encoding: str = "utf-8",
    strip: bool = False,
    input_bytes: bytes | None = None,
    no_optional_locks: bool = False,
    disable_fsmonitor: bool = False,
    use_dash_c: bool = False,
    timeout: float | None = None,
    max_stdout_bytes: int | None = None,
    error_factory: Callable[[str], Exception] | None = None,
) -> Any:
    """Run a git subprocess with optional stdout bounds and caller-owned errors."""
    command = _build_git_command(
        root,
        args,
        no_optional_locks=no_optional_locks,
        disable_fsmonitor=disable_fsmonitor,
        use_dash_c=use_dash_c,
    )
    cwd = None if use_dash_c else root
    allowed_codes = tuple(allowed) if allowed is not None else ((0,) if check else None)

    if max_stdout_bytes is not None:
        try:
            with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
                run_input = (
                    input_bytes.encode(encoding)
                    if isinstance(input_bytes, str)
                    else input_bytes
                )
                result = subprocess.run(
                    command,
                    cwd=cwd,
                    input=run_input,
                    stdout=output,
                    stderr=errors,
                    timeout=timeout,
                    check=False,
                )
                if allowed_codes is not None and result.returncode not in allowed_codes:
                    action = args[0] if args else "command"
                    message = f"git {action} failed (exit {result.returncode})"
                    if error_factory is not None:
                        raise error_factory(message)
                    errors.seek(0)
                    raise subprocess.CalledProcessError(
                        result.returncode, command, stderr=errors.read()
                    )
                if output.tell() > max_stdout_bytes:
                    message = f"git output exceeds {max_stdout_bytes // 1048576} MiB; audit stopped"
                    if error_factory is not None:
                        raise error_factory(message)
                    raise ValueError(message)
                output.seek(0)
                data = output.read()
                errors.seek(0)
                err_data = errors.read()
        except OSError as exc:
            if error_factory is not None:
                raise error_factory(str(exc)) from exc
            raise
        if return_result:
            return subprocess.CompletedProcess(
                command,
                result.returncode,
                data.decode(encoding) if text else data,
                err_data.decode(encoding, errors="replace") if text else err_data,
            )
        if text:
            decoded = data.decode(encoding)
            return decoded.strip() if strip else decoded
        return data

    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            check=False,
            input=input_bytes,
            text=text,
            encoding=encoding if text else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
    except OSError as exc:
        if error_factory is not None:
            raise error_factory(str(exc)) from exc
        raise

    if allowed_codes is not None and completed.returncode not in allowed_codes:
        stderr = completed.stderr if isinstance(completed.stderr, str) else completed.stderr.decode(encoding, errors="replace")
        if error_factory is not None:
            raise error_factory(stderr.strip())
        raise subprocess.CalledProcessError(
            completed.returncode,
            command,
            output=completed.stdout,
            stderr=completed.stderr,
        )

    if return_result:
        return completed
    output_value = completed.stdout
    return output_value.strip() if (text and strip) else output_value


def read_json(path: Path | str, *, encoding: str = "utf-8") -> Any:
    """Read and parse a UTF-8 JSON file."""
    return json.loads(Path(path).read_text(encoding=encoding))


def write_json(
    path: Path | str,
    payload: Any,
    *,
    indent: int | None = 2,
    sort_keys: bool = True,
    compact: bool = False,
    ensure_ascii: bool = True,
    atomic: bool = False,
    trailing_newline: bool = True,
    mkdir: bool = True,
    encoding: str = "utf-8",
) -> None:
    """Serialize and write JSON, supporting compact and atomic temp-file modes."""
    target = Path(path)
    if mkdir:
        target.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        serialized = json.dumps(
            payload,
            ensure_ascii=ensure_ascii,
            sort_keys=sort_keys,
            separators=(",", ":"),
        )
    else:
        serialized = json.dumps(
            payload,
            ensure_ascii=ensure_ascii,
            indent=indent,
            sort_keys=sort_keys,
        )
    if trailing_newline:
        serialized += "\n"
    encoded = serialized.encode(encoding)
    if atomic:
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=target.parent,
                prefix=f".{target.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary = Path(handle.name)
                handle.write(encoded)
            temporary.replace(target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    else:
        target.write_bytes(encoded)


def sha256_file(path: Path | str) -> str:
    """Return the lowercase hex SHA-256 digest of a file using hashlib.file_digest."""
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
