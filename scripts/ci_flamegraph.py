from __future__ import annotations

import argparse
from collections import Counter
import html
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence

if __package__:
    from scripts.tooling_io import read_json, write_json
else:
    _tooling_dir = str(Path(__file__).resolve().parent)
    if _tooling_dir not in sys.path:
        sys.path.insert(0, _tooling_dir)
    from tooling_io import read_json, write_json  # type: ignore[no-redef]


DEFAULT_SAMPLE_RATE_HZ = 20
DEFAULT_TOP_LIMIT = 30
TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})
RAW_FOLDED_GLOB = "worker-*.folded"

_SITECUSTOMIZE_SOURCE = '''
from __future__ import annotations

import atexit
from collections import Counter
import os
import signal
import sys
import threading
import time
from pathlib import Path

_OUT_DIR = os.environ.get("QUORUNE_FLAMEGRAPH_RAW_DIR", "")
_ENABLED = bool(_OUT_DIR)
_INTERVAL = 1.0 / max(1.0, float(os.environ.get("QUORUNE_CI_FLAMEGRAPH_RATE", "20")))
_COUNTS: Counter[str] = Counter()
_STOP = threading.Event()
_WRITTEN = False
_LOCK = threading.Lock()
_MY_IDENT = threading.get_ident()


def _format_frame(frame) -> str:
    code = frame.f_code
    filename = code.co_filename
    return f"{code.co_name} ({filename}:{frame.f_lineno})"


def _sample_once() -> None:
    frames = sys._current_frames()
    for tid, frame in frames.items():
        if tid == _MY_IDENT:
            continue
        stack = []
        cur = frame
        depth = 0
        while cur is not None and depth < 96:
            stack.append(_format_frame(cur))
            cur = cur.f_back
            depth += 1
        if stack:
            stack.reverse()
            _COUNTS[";".join(stack)] += 1


def _worker() -> None:
    global _MY_IDENT
    _MY_IDENT = threading.get_ident()
    while not _STOP.wait(_INTERVAL):
        try:
            _sample_once()
        except Exception:
            pass


def _flush() -> None:
    global _WRITTEN
    with _LOCK:
        if _WRITTEN or not _OUT_DIR:
            return
        _WRITTEN = True
    _STOP.set()
    if not _COUNTS:
        return
    try:
        out = Path(_OUT_DIR)
        out.mkdir(parents=True, exist_ok=True)
        target = out / f"worker-{os.getpid()}.folded"
        tmp = out / f".worker-{os.getpid()}.folded.tmp"
        lines = [f"{stack} {count}\\n" for stack, count in _COUNTS.items()]
        tmp.write_text("".join(lines), encoding="utf-8", newline="\\n")
        os.replace(tmp, target)
    except Exception:
        pass


def _install_sigterm() -> None:
    if not hasattr(signal, "SIGTERM"):
        return
    prev = signal.getsignal(signal.SIGTERM)

    def _handler(signum, frame):
        _flush()
        if callable(prev):
            prev(signum, frame)
        elif prev == signal.SIG_DFL:
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            os.kill(os.getpid(), signal.SIGTERM)

    try:
        signal.signal(signal.SIGTERM, _handler)
    except (ValueError, OSError):
        pass


if _ENABLED:
    atexit.register(_flush)
    _install_sigterm()
    _THREAD = threading.Thread(target=_worker, name="quorune-flamegraph-sampler", daemon=True)
    _THREAD.start()
'''.lstrip()


def is_flamegraph_enabled(env: Mapping[str, str] | None = None) -> bool:
    source = os.environ if env is None else env
    raw = source.get("QUORUNE_CI_FLAMEGRAPH", "").strip().lower()
    return raw in TRUTHY_VALUES


def resolve_sample_rate(
    explicit: int | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    if explicit is not None:
        return max(1, min(1000, int(explicit)))
    source = os.environ if env is None else env
    raw = source.get("QUORUNE_CI_FLAMEGRAPH_RATE", "").strip()
    if not raw:
        return DEFAULT_SAMPLE_RATE_HZ
    try:
        return max(1, min(1000, int(raw)))
    except ValueError:
        return DEFAULT_SAMPLE_RATE_HZ


def _read_ptrace_scope() -> int | None:
    path = Path("/proc/sys/kernel/yama/ptrace_scope")
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _can_passwordless_sudo() -> bool:
    sudo = shutil.which("sudo")
    if not sudo:
        return False
    try:
        result = subprocess.run(
            [sudo, "-n", "true"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def build_pyspy_command(
    *,
    pid: int,
    output_path: Path,
    rate_hz: int,
    pyspy_bin: str | None = None,
    use_sudo: bool = False,
) -> list[str]:
    binary = pyspy_bin or shutil.which("py-spy")
    if not binary:
        raise FileNotFoundError("py-spy executable not found")
    cmd = [
        binary,
        "record",
        "--pid",
        str(pid),
        "--subprocesses",
        "--rate",
        str(rate_hz),
        "--format",
        "speedscope",
        "--output",
        str(output_path),
    ]
    if use_sudo:
        sudo = shutil.which("sudo") or "sudo"
        return [sudo, "-n", *cmd]
    return cmd


def select_backend(
    requested: str = "auto",
    *,
    pyspy_bin: str | None = None,
    platform: str | None = None,
) -> tuple[str, bool, list[str]]:
    """Return (backend_name, use_sudo, warnings).

    On ubuntu-latest, Yama ptrace_scope is typically 1. We never run pytest
    under sudo; instead we attach ``sudo -n <abs py-spy>`` to the unprivileged
    pytest PID when passwordless sudo is available. If py-spy is absent or
    ptrace is blocked, we fall back to the zero-dependency subprocess sampler.
    """
    warnings: list[str] = []
    mode = (requested or "auto").strip().lower()
    if mode not in {"auto", "pyspy", "sampler"}:
        warnings.append(f"Unknown flamegraph backend {requested!r}; using auto")
        mode = "auto"
    if mode == "sampler":
        return "sampler", False, warnings

    plat = sys.platform if platform is None else platform
    binary = pyspy_bin if pyspy_bin is not None else shutil.which("py-spy")
    if not binary:
        warnings.append("py-spy not found; falling back to built-in folded-stack sampler")
        return "sampler", False, warnings

    if plat.startswith("linux"):
        scope = _read_ptrace_scope()
        is_root = hasattr(os, "geteuid") and os.geteuid() == 0
        if is_root or scope == 0:
            return "pyspy", False, warnings
        if _can_passwordless_sudo():
            return "pyspy", True, warnings
        warnings.append(
            f"ptrace_scope={scope} without passwordless sudo; falling back to built-in sampler"
        )
        return "sampler", False, warnings

    if mode == "pyspy":
        return "pyspy", False, warnings
    warnings.append(
        f"auto mode on {plat!r} prefers built-in folded-stack sampler over py-spy"
    )
    return "sampler", False, warnings


def parse_folded_file(path: Path) -> tuple[Counter[str], Counter[str], float]:
    self_counts: Counter[str] = Counter()
    cum_counts: Counter[str] = Counter()
    total = 0.0
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        sep = line.rfind(" ")
        if sep <= 0:
            continue
        stack_str = line[:sep].strip()
        raw_count = line[sep + 1 :].strip()
        try:
            weight = float(raw_count)
        except ValueError:
            continue
        if weight <= 0 or not stack_str:
            continue
        frames = [part.strip() for part in stack_str.split(";") if part.strip()]
        if not frames:
            continue
        total += weight
        self_counts[frames[-1]] += weight
        for frame in set(frames):
            cum_counts[frame] += weight
    return self_counts, cum_counts, total


def _format_speedscope_frame(frame_obj: Mapping[str, Any]) -> str:
    name = str(frame_obj.get("name") or "<unknown>")
    filename = frame_obj.get("file")
    line = frame_obj.get("line")
    if filename:
        if line is not None:
            return f"{name} ({filename}:{line})"
        return f"{name} ({filename})"
    return name


def parse_speedscope_file(path: Path) -> tuple[Counter[str], Counter[str], float]:
    data = read_json(path)
    shared_frames = data.get("shared", {}).get("frames", [])
    labels = [
        _format_speedscope_frame(frame) if isinstance(frame, Mapping) else str(frame)
        for frame in shared_frames
    ]
    self_counts: Counter[str] = Counter()
    cum_counts: Counter[str] = Counter()
    total = 0.0

    for profile in data.get("profiles", []):
        if not isinstance(profile, Mapping):
            continue
        ptype = profile.get("type")
        if ptype == "sampled":
            samples = profile.get("samples", [])
            weights = profile.get("weights", [])
            for idx, sample in enumerate(samples):
                if not isinstance(sample, list) or not sample:
                    continue
                weight = (
                    float(weights[idx])
                    if isinstance(weights, list) and idx < len(weights)
                    else 1.0
                )
                if weight <= 0:
                    continue
                resolved = [
                    labels[fidx] if isinstance(fidx, int) and 0 <= fidx < len(labels) else f"frame#{fidx}"
                    for fidx in sample
                ]
                total += weight
                self_counts[resolved[-1]] += weight
                for label in set(resolved):
                    cum_counts[label] += weight
        elif ptype == "evented":
            events = profile.get("events", [])
            stack: list[tuple[str, float]] = []
            for event in events:
                if not isinstance(event, Mapping):
                    continue
                etype = event.get("type")
                fidx = event.get("frame")
                at = float(event.get("at", 0.0))
                label = (
                    labels[fidx] if isinstance(fidx, int) and 0 <= fidx < len(labels) else f"frame#{fidx}"
                )
                if etype == "O":
                    stack.append((label, at))
                elif etype == "C" and stack:
                    open_label, started = stack.pop()
                    duration = max(0.0, at - started)
                    if duration > 0:
                        total += duration
                        self_counts[open_label] += duration
                        cum_counts[open_label] += duration
    return self_counts, cum_counts, total


def merge_folded_files(output_dir: Path) -> Path | None:
    raw_files = sorted(output_dir.glob(RAW_FOLDED_GLOB))
    merged_path = output_dir / "profile.folded"
    if not raw_files:
        return merged_path if merged_path.is_file() else None
    counts: Counter[str] = Counter()
    if merged_path.is_file():
        for raw_line in merged_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            sep = line.rfind(" ")
            if sep <= 0:
                continue
            try:
                counts[line[:sep].strip()] += float(line[sep + 1 :].strip())
            except ValueError:
                continue
    for raw_file in raw_files:
        for raw_line in raw_file.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            sep = line.rfind(" ")
            if sep <= 0:
                continue
            try:
                counts[line[:sep].strip()] += float(line[sep + 1 :].strip())
            except ValueError:
                continue
    if counts:
        output_dir.mkdir(parents=True, exist_ok=True)
        lines = [
            f"{stack} {int(weight) if float(weight).is_integer() else weight}\n"
            for stack, weight in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        ]
        merged_path.write_text("".join(lines), encoding="utf-8", newline="\n")
    for raw_file in raw_files:
        try:
            raw_file.unlink()
        except OSError:
            pass
    return merged_path if merged_path.is_file() else None


def write_flamegraph_svg(folded_path: Path, svg_path: Path, *, title: str = "CI Flamegraph") -> bool:
    """Emit a compact, self-contained SVG icicle/flamegraph from folded stacks."""
    stacks: list[tuple[list[str], float]] = []
    total = 0.0
    for raw_line in folded_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        sep = line.rfind(" ")
        if sep <= 0:
            continue
        try:
            weight = float(line[sep + 1 :].strip())
        except ValueError:
            continue
        frames = [f.strip() for f in line[:sep].split(";") if f.strip()]
        if weight > 0 and frames:
            stacks.append((frames, weight))
            total += weight
    if not stacks or total <= 0:
        return False

    # Collapse identical prefixes into a tree for clean horizontal bars.
    class _Node:
        __slots__ = ("name", "value", "children")

        def __init__(self, name: str) -> None:
            self.name = name
            self.value = 0.0
            self.children: dict[str, _Node] = {}

    root = _Node("all")
    root.value = total
    max_depth = 0
    for frames, weight in stacks:
        node = root
        max_depth = max(max_depth, len(frames))
        for frame in frames:
            child = node.children.get(frame)
            if child is None:
                child = _Node(frame)
                node.children[frame] = child
            child.value += weight
            node = child

    width = 1200.0
    row_h = 18.0
    header_h = 34.0
    max_render_depth = min(max_depth, 48)
    height = header_h + (max_render_depth + 1) * row_h + 12.0
    min_px = 1.5
    rects: list[str] = []

    def _color(name: str) -> str:
        h = hash(name) & 0xFFFFFF
        r = 205 + (h % 50)
        g = 110 + ((h >> 8) % 105)
        b = 55 + ((h >> 16) % 70)
        return f"rgb({r},{g},{b})"

    def _walk(node: _Node, depth: int, x: float) -> None:
        if depth > max_render_depth:
            return
        w = (node.value / total) * width
        if w < min_px:
            return
        y = header_h + (max_render_depth - depth) * row_h
        pct = (node.value / total) * 100.0
        escaped = html.escape(f"{node.name} ({node.value:g} samples, {pct:.1f}%)")
        short = html.escape(node.name[: max(1, int(w / 6.5))])
        rects.append(
            f'<g><title>{escaped}</title>'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(0.5, w - 0.5):.1f}" height="{row_h - 1:.1f}" '
            f'fill="{_color(node.name)}" rx="1"/>'
            + (
                f'<text x="{x + 3:.1f}" y="{y + 13:.1f}" font-size="11" font-family="monospace" fill="#111">{short}</text>'
                if w >= 42.0
                else ""
            )
            + "</g>"
        )
        cx = x
        for child in sorted(node.children.values(), key=lambda c: (-c.value, c.name)):
            _walk(child, depth + 1, cx)
            cx += (child.value / total) * width

    _walk(root, 0, 0.0)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.0f} {height:.0f}">'
        f'<rect width="100%" height="100%" fill="#f9fafb"/>'
        f'<text x="12" y="22" font-size="15" font-family="sans-serif" font-weight="600" fill="#111">'
        f'{html.escape(title)} ({total:g} samples)</text>'
        + "".join(rects)
        + "</svg>\n"
    )
    svg_path.write_text(svg, encoding="utf-8", newline="\n")
    return True


def _load_slowest_modules(result_json: Path | None, limit: int = DEFAULT_TOP_LIMIT) -> list[dict[str, Any]]:
    if result_json is None or not result_json.is_file():
        return []
    try:
        document = read_json(result_json)
    except (OSError, json.JSONDecodeError):
        return []
    timings = document.get("module_timings")
    if not isinstance(timings, list):
        return []
    rows = [
        {
            "module": str(entry["module"]),
            "worker_elapsed_seconds": float(entry["worker_elapsed_seconds"]),
        }
        for entry in timings
        if isinstance(entry, Mapping)
        and isinstance(entry.get("module"), str)
        and isinstance(entry.get("worker_elapsed_seconds"), (int, float))
    ]
    rows.sort(key=lambda item: (-item["worker_elapsed_seconds"], item["module"]))
    return rows[:limit]


def _top_entries(counts: Counter[str], total: float, limit: int) -> list[dict[str, Any]]:
    denom = total if total > 0 else 1.0
    return [
        {
            "frame": frame,
            "samples": int(value) if float(value).is_integer() else round(float(value), 3),
            "pct": round((float(value) / denom) * 100.0, 2),
        }
        for frame, value in counts.most_common(limit)
    ]


def build_top_frames_summary(
    *,
    output_dir: Path,
    shard: str,
    backend: str = "unknown",
    sample_rate_hz: int = DEFAULT_SAMPLE_RATE_HZ,
    elapsed_seconds: float | None = None,
    exit_code: int | None = None,
    result_json: Path | None = None,
    warnings: Sequence[str] = (),
    top_limit: int = DEFAULT_TOP_LIMIT,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    merged_folded = merge_folded_files(output_dir)
    speedscope_path = output_dir / "profile.speedscope.json"
    all_warnings = list(warnings)

    self_counts: Counter[str] = Counter()
    cum_counts: Counter[str] = Counter()
    total = 0.0
    source_file: str | None = None
    detected_backend = backend

    if speedscope_path.is_file() and speedscope_path.stat().st_size > 0:
        try:
            self_counts, cum_counts, total = parse_speedscope_file(speedscope_path)
            source_file = speedscope_path.name
            if detected_backend == "unknown":
                detected_backend = "pyspy"
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            all_warnings.append(f"Failed to parse {speedscope_path.name}: {exc}")

    if source_file is None and merged_folded is not None and merged_folded.is_file():
        try:
            self_counts, cum_counts, total = parse_folded_file(merged_folded)
            source_file = merged_folded.name
            if detected_backend == "unknown":
                detected_backend = "sampler"
            try:
                write_flamegraph_svg(
                    merged_folded,
                    output_dir / "profile.svg",
                    title=f"CI Flamegraph: {shard}",
                )
            except OSError as exc:
                all_warnings.append(f"Failed to write profile.svg: {exc}")
        except OSError as exc:
            all_warnings.append(f"Failed to parse {merged_folded.name}: {exc}")

    summary: dict[str, Any] = {
        "schema_version": 1,
        "shard": shard,
        "backend": detected_backend,
        "sample_rate_hz": sample_rate_hz,
        "total_samples": int(total) if float(total).is_integer() else round(float(total), 3),
        "elapsed_seconds": None if elapsed_seconds is None else round(float(elapsed_seconds), 3),
        "exit_code": exit_code,
        "source_file": source_file,
        "warnings": all_warnings,
        "top_self": _top_entries(self_counts, total, top_limit),
        "top_cumulative": _top_entries(cum_counts, total, top_limit),
        "slowest_modules": _load_slowest_modules(result_json, limit=top_limit),
    }
    summary_path = output_dir / "top-frames.json"
    write_json(summary_path, summary, indent=2, sort_keys=True, ensure_ascii=True, trailing_newline=True, mkdir=False)
    return summary


def _stop_process(proc: subprocess.Popen[Any] | None, *, timeout_s: float = 5.0) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
    except OSError:
        return
    try:
        proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except OSError:
            pass


def run_wrapped(
    command: Sequence[str],
    *,
    shard: str,
    output_dir: Path,
    result_json: Path | None = None,
    sample_rate_hz: int | None = None,
    backend_request: str = "auto",
    env: Mapping[str, str] | None = None,
) -> int:
    if not command:
        raise ValueError("Missing command to execute")
    base_env = dict(os.environ if env is None else env)
    if not is_flamegraph_enabled(base_env):
        return subprocess.run(list(command), env=base_env, check=False).returncode

    rate_hz = resolve_sample_rate(sample_rate_hz, base_env)
    output_dir.mkdir(parents=True, exist_ok=True)
    backend, use_sudo, warnings = select_backend(backend_request)
    child_env = dict(base_env)
    child_env["QUORUNE_CI_FLAMEGRAPH_RATE"] = str(rate_hz)

    started = time.monotonic()
    exit_code: int | None = None
    pyspy_proc: subprocess.Popen[Any] | None = None
    child_proc: subprocess.Popen[Any] | None = None
    temp_dir_ctx: tempfile.TemporaryDirectory[str] | None = None
    received_signal: list[int] = []

    prev_sigterm = None
    if hasattr(signal, "SIGTERM"):
        prev_sigterm = signal.getsignal(signal.SIGTERM)

        def _handle_sigterm(signum: int, _frame: Any) -> None:
            received_signal.append(signum)
            if pyspy_proc is not None and pyspy_proc.poll() is None:
                try:
                    pyspy_proc.terminate()
                except OSError:
                    pass
            if child_proc is not None and child_proc.poll() is None:
                try:
                    child_proc.terminate()
                except OSError:
                    pass

        try:
            signal.signal(signal.SIGTERM, _handle_sigterm)
        except (ValueError, OSError):
            prev_sigterm = None

    try:
        if backend == "sampler":
            temp_dir_ctx = tempfile.TemporaryDirectory(prefix="quorune-flamegraph-")
            site_dir = Path(temp_dir_ctx.name)
            (site_dir / "sitecustomize.py").write_text(
                _SITECUSTOMIZE_SOURCE,
                encoding="utf-8",
                newline="\n",
            )
            existing_pythonpath = child_env.get("PYTHONPATH", "")
            child_env["PYTHONPATH"] = (
                f"{site_dir}{os.pathsep}{existing_pythonpath}"
                if existing_pythonpath
                else str(site_dir)
            )
            child_env["QUORUNE_FLAMEGRAPH_RAW_DIR"] = str(output_dir.resolve())

        child_proc = subprocess.Popen(list(command), env=child_env)

        if backend == "pyspy":
            speedscope_path = output_dir / "profile.speedscope.json"
            try:
                pyspy_cmd = build_pyspy_command(
                    pid=child_proc.pid,
                    output_path=speedscope_path,
                    rate_hz=rate_hz,
                    use_sudo=use_sudo,
                )
                pyspy_proc = subprocess.Popen(
                    pyspy_cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                    errors="replace",
                )
                time.sleep(0.25)
                if pyspy_proc.poll() is not None and pyspy_proc.returncode not in (0, None):
                    stderr_text = ""
                    if pyspy_proc.stderr is not None:
                        stderr_text = (pyspy_proc.stderr.read() or "").strip()
                    warnings.append(
                        f"py-spy exited early (rc={pyspy_proc.returncode}): {stderr_text[:240]}"
                    )
                    backend = "pyspy-failed"
            except (OSError, FileNotFoundError) as exc:
                warnings.append(f"Failed to start py-spy: {exc}")
                backend = "pyspy-failed"

        exit_code = child_proc.wait()
        if received_signal and exit_code is None:
            exit_code = 128 + received_signal[0]
        return exit_code
    finally:
        if prev_sigterm is not None and hasattr(signal, "SIGTERM"):
            try:
                signal.signal(signal.SIGTERM, prev_sigterm)
            except (ValueError, OSError):
                pass
        _stop_process(pyspy_proc, timeout_s=8.0)
        if pyspy_proc is not None and pyspy_proc.stderr is not None:
            try:
                pyspy_proc.stderr.close()
            except OSError:
                pass
        if temp_dir_ctx is not None:
            try:
                temp_dir_ctx.cleanup()
            except OSError:
                pass
        elapsed = time.monotonic() - started
        try:
            build_top_frames_summary(
                output_dir=output_dir,
                shard=shard,
                backend=backend,
                sample_rate_hz=rate_hz,
                elapsed_seconds=elapsed,
                exit_code=exit_code,
                result_json=result_json,
                warnings=warnings,
            )
        except Exception as exc:
            print(f"[ci_flamegraph] warning: failed to finalize summary: {exc}", file=sys.stderr, flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Env-gated flamegraph capture and summary wrapper for CI Python shards"
    )
    subparsers = parser.add_subparsers(dest="operation", required=True)

    run_p = subparsers.add_parser("run")
    run_p.add_argument("--shard", required=True)
    run_p.add_argument("--output-dir", required=True)
    run_p.add_argument("--result-json")
    run_p.add_argument("--rate", type=int)
    run_p.add_argument(
        "--backend",
        choices=("auto", "pyspy", "sampler"),
        default=os.environ.get("QUORUNE_CI_FLAMEGRAPH_BACKEND", "auto"),
    )
    run_p.add_argument("command", nargs=argparse.REMAINDER)

    fin_p = subparsers.add_parser("finalize")
    fin_p.add_argument("--shard", required=True)
    fin_p.add_argument("--output-dir", required=True)
    fin_p.add_argument("--result-json")
    fin_p.add_argument("--exit-code", type=int)

    args = parser.parse_args(argv)
    if args.operation == "run":
        cmd = list(args.command)
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        if not cmd:
            parser.error("run requires a command after --")
        return run_wrapped(
            cmd,
            shard=args.shard,
            output_dir=Path(args.output_dir),
            result_json=Path(args.result_json) if args.result_json else None,
            sample_rate_hz=args.rate,
            backend_request=args.backend,
        )

    build_top_frames_summary(
        output_dir=Path(args.output_dir),
        shard=args.shard,
        backend="unknown",
        sample_rate_hz=resolve_sample_rate(),
        exit_code=args.exit_code,
        result_json=Path(args.result_json) if args.result_json else None,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
