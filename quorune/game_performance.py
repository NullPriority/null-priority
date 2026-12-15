from __future__ import annotations

from collections import Counter
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from random import Random
import sys
from threading import Condition, Thread, get_ident
from time import monotonic, perf_counter_ns, thread_time_ns, time_ns
from types import CodeType, FrameType
from typing import Awaitable, Callable, TypeVar


_T = TypeVar("_T")
_ROOT = Path(__file__).resolve().parents[1]
_RESERVOIR_SIZE = 256
_sample_index = Random().randrange  # Independent of rules and replay randomness.
_MAX_DEPTH = 23
_ROOT_DEPTH = 8
_INTERVAL = 0.005


@lru_cache(maxsize=4096)
def _label(code: CodeType) -> str | None:
    source = Path(code.co_filename)
    if source.is_relative_to(_ROOT):
        parts = source.relative_to(_ROOT).parts
        if parts[0] in {"quorune", "server"}:
            return ".".join((*parts[:-1], source.stem)) + ":" + code.co_name + ":" + str(code.co_firstlineno)
    return None


def _stack(frame: FrameType | None, boundary: FrameType) -> tuple[str, ...]:
    frames = []
    while frame is not None and frame is not boundary:
        if label := _label(frame.f_code):
            frames.append(label)
        frame = frame.f_back
    if frame is not boundary:
        return ()
    frames.reverse()
    if len(frames) <= _MAX_DEPTH:
        return tuple(frames)
    # Preserve the entry path and the functions actually running in a deep call.
    return (*frames[:_ROOT_DEPTH], "[intermediate frames omitted]", *frames[-(_MAX_DEPTH - _ROOT_DEPTH - 1):])


@dataclass(slots=True)
class GameWorkSpan:
    name: str
    wall_ms: float = 0
    cpu_ms: float = 0
    spans: list[GameWorkSpan] = field(default_factory=list)

    def payload(self) -> dict:
        return {"name": self.name, "wall_ms": self.wall_ms, "cpu_ms": self.cpu_ms,
                "spans": [span.payload() for span in self.spans]}

    def finish(self, wall: int, cpu: int) -> None:
        self.wall_ms = round((perf_counter_ns() - wall) / 1_000_000, 3)
        self.cpu_ms = round((thread_time_ns() - cpu) / 1_000_000, 3)


_ACTIVE_SPAN: ContextVar[GameWorkSpan | None] = ContextVar("active_game_work_span", default=None)


def measure_game_work(name: str, work: Callable[..., _T], /, *args, **kwargs) -> _T:
    parent = _ACTIVE_SPAN.get()
    if parent is None:
        return work(*args, **kwargs)
    span = GameWorkSpan(name)
    parent.spans.append(span)
    token = _ACTIVE_SPAN.set(span)
    wall, cpu = perf_counter_ns(), thread_time_ns()
    try:
        return work(*args, **kwargs)
    finally:
        span.finish(wall, cpu)
        _ACTIVE_SPAN.reset(token)


@dataclass(slots=True)
class GameWorkPhase(GameWorkSpan):
    reservoir: list[tuple[str, ...]] = field(default_factory=list)
    mapped_samples: int = 0
    unmapped_samples: int = 0

    def capture(self, stack: tuple[str, ...]) -> None:
        if not stack:
            self.unmapped_samples += 1
            return
        self.mapped_samples += 1
        if len(self.reservoir) < _RESERVOIR_SIZE:
            self.reservoir.append(stack)
        else:
            # Algorithm R gives each mapped observation equal inclusion
            # probability, including paths first encountered late in a phase.
            slot = _sample_index(self.mapped_samples)
            if slot < _RESERVOIR_SIZE:
                self.reservoir[slot] = stack

    def payload(self) -> dict:
        counts = Counter(self.reservoir)
        return {**GameWorkSpan.payload(self), "unmapped_samples": self.unmapped_samples,
                "mapped_samples": self.mapped_samples,
                "stacks": [{"frames": frames, "samples": count} for frames, count in counts.items()]}


class GameStackSampler:
    """One collector for synchronous game work, with no idle polling."""

    def __init__(self) -> None:
        self._condition = Condition()
        self._work: dict[int, tuple[GameWorkPhase, FrameType]] = {}
        self._thread: Thread | None = None
        self._closed = False

    def _sample(self) -> None:
        with self._condition:
            while not self._closed:
                if not self._work:
                    self._condition.wait()
                    continue
                deadline = monotonic() + _INTERVAL
                while not self._closed and self._work and (remaining := deadline - monotonic()) > 0:
                    self._condition.wait(remaining)
                if self._closed or not self._work:
                    continue
                try:
                    frames = sys._current_frames()
                    for identity, (phase, boundary) in self._work.items():
                        phase.capture(_stack(frames.get(identity), boundary))
                    del frames
                except Exception:
                    # The phase timer still works if frame inspection is unavailable.
                    for phase, _ in self._work.values():
                        phase.unmapped_samples += 1

    def run(self, phase: GameWorkPhase, work: Callable[..., _T], /, *args, **kwargs) -> _T:
        identity = get_ident()
        boundary = sys._getframe()
        wall, cpu = perf_counter_ns(), thread_time_ns()
        registered = False
        try:
            with self._condition:
                if not self._closed and identity not in self._work:
                    if self._thread is None:
                        thread = Thread(target=self._sample, name="game-stack-sampler", daemon=True)
                        thread.start()
                        self._thread = thread
                    self._work[identity] = (phase, boundary)
                    self._condition.notify()
                    registered = True
        except (OSError, RuntimeError):
            pass
        token = _ACTIVE_SPAN.set(phase)
        try:
            return work(*args, **kwargs)
        finally:
            phase.finish(wall, cpu)
            _ACTIVE_SPAN.reset(token)
            if registered:
                with self._condition:
                    self._work.pop(identity, None)
                    self._condition.notify()
            del boundary

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()
        if self._thread is not None:
            self._thread.join()


class GameWorkTrace:
    def __init__(self, sampler: GameStackSampler, kind: str, queued_at: float) -> None:
        self.sampler = sampler
        self.kind = kind
        self.started_ns = perf_counter_ns()
        self.at_ms = time_ns() // 1_000_000
        self.queue_ms = round(max(0, self.started_ns / 1_000_000 - queued_at * 1000), 3)
        self.phases: list[GameWorkPhase] = []
        self.response: dict[str, bool | int] | None = None

    def run(self, phase_name: str, work: Callable[..., _T], /, *args, **kwargs) -> _T:
        phase = GameWorkPhase(phase_name)
        self.phases.append(phase)
        return self.sampler.run(phase, work, *args, **kwargs)

    async def wait_for(self, phase_name: str, result: Awaitable[_T]) -> _T:
        """Record waiting time while the worker reports its own CPU samples."""
        phase = GameWorkPhase(phase_name)
        self.phases.append(phase)
        started = perf_counter_ns()
        try:
            return await result
        finally:
            phase.wall_ms = round((perf_counter_ns() - started) / 1_000_000, 3)

    def payload(self) -> dict:
        wall_ms = round((perf_counter_ns() - self.started_ns) / 1_000_000, 3)
        phases = [phase.payload() for phase in self.phases]
        overhead = round(max(0, wall_ms - sum(row["wall_ms"] for row in phases)), 3)
        if overhead:
            phases.append({"name": "Actor overhead", "wall_ms": overhead, "spans": [], "unmapped_samples": 0, "stacks": []})
        return {"kind": self.kind, "at_ms": self.at_ms, "queue_ms": self.queue_ms,
                "wall_ms": wall_ms, "phases": phases, **({"response": self.response} if self.response else {})}
